"""Career sitemaps as a source of postings (ADR-0023, #104).

An employer's career sitemap lists every open posting and is meant for
programs. Each run reads the sitemap of every active ``career_sitemap``
source once; for each posting not yet stored, it fetches the employer's page
once and takes title and location from it. The source's name is the
employer. The posting text is not stored.

A source may carry a path pattern (#113): only sitemap entries whose path
matches it count as postings, so sitemaps of whole websites can be used.
Entries whose address contains a keyword of an active must-have exclusion
rule on the title are dropped before their page is fetched (ADR-0024, early
selection) and only counted. Title and location come from schema.org
``JobPosting`` data where a page carries it, otherwise from the page head.

Role fit reads the posting text of these pages at classification time (#105):
``TextReader`` fetches a page again, takes the ``description`` of its
``JobPosting`` data and shortens it. The text is passed to the model only;
it is neither stored nor logged.

Access is fair: requests identify Klarflux, respect robots.txt, stay on the
sitemap's host, are spaced, and are capped per run, so a large first load
spreads over several days. Logs and summary carry counts only (P8). A blocked
or failing source gives a notice and never fails the run.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ElementTree
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date
from urllib.parse import unquote, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

from pydantic import ValidationError

from klarflux import settings
from klarflux.fetching import (
    DEADLINE,
    USER_AGENT,
    Fetcher,
    FetchError,
    TimeLimitReached,
    UrlFetcher,
)
from klarflux.models import (
    Posting,
    Rule,
    RuleMatch,
    RuleStatus,
    RuleStrength,
    RuleTarget,
    Source,
    SourceType,
)
from klarflux.posting_page import parse_page, posting_text
from klarflux.rules import contains
from klarflux.sitemap_files import page_addresses
from klarflux.storage import Storage

DEFAULT_MAX_PAGES = settings.SITEMAP_MAX_PAGES.default
DEFAULT_DELAY_SECONDS = settings.DELAY_SECONDS.default

NOTICE_CAP = "Not every new posting of the career sitemaps was fetched; the next run continues."
NOTICE_BLOCKED = "A career sitemap is blocked by robots.txt and was skipped."
NOTICE_FAILED = "A career sitemap could not be read; the next run tries again."
NOTICE_NOT_COVERED = (
    "A career sitemap has parts or pages that are not read; check the source's address."
)
NOTICE_PAGES_FAILED = "Some posting pages could not be read; the next run tries again."


def slug_words(address: str) -> str:
    """The words of a page address, for early selection before the page is fetched."""
    path = unquote(urlsplit(address).path)
    return " ".join(re.split(r"[/\-_.]+", path)).strip()


def exclusion_rules(rules: Iterable[Rule]) -> list[Rule]:
    """Active must-have exclusion rules on the title: the only rules applied to addresses."""
    return [
        rule
        for rule in rules
        if rule.status is RuleStatus.ACTIVE
        and rule.strength is RuleStrength.MUST_HAVE
        and rule.match is RuleMatch.EXCLUDE
        and rule.target is RuleTarget.TITLE
    ]


def excluded(address: str, rules: Iterable[Rule]) -> bool:
    words = slug_words(address)
    return any(contains(words, keyword) for rule in rules for keyword in rule.keywords)


@dataclass
class SitemapStep:
    """Outcome of the career sitemap step: postings plus counts and notices."""

    postings: list[Posting] = field(default_factory=list)
    sources: int = 0
    pages_fetched: int = 0
    pages_skipped: int = 0
    pending: int = 0
    errors: Counter[str] = field(default_factory=Counter)
    notices: list[str] = field(default_factory=list)
    attempted: set[str] = field(default_factory=set)
    failed: dict[str, str] = field(default_factory=dict)


def _robots(fetcher: Fetcher, url: str) -> RobotFileParser:
    parts = urlsplit(url)
    robots = RobotFileParser()
    try:
        text = fetcher.get(urlunsplit((parts.scheme, parts.netloc, "/robots.txt", "", "")))
    except TimeLimitReached:
        raise
    except FetchError as error:
        missing = error.status is not None and 400 <= error.status < 500
        robots.parse(["User-agent: *", "Allow: /" if missing else "Disallow: /"])
        return robots
    robots.parse(text.decode("utf-8", "replace").splitlines())
    return robots


class TextReader:
    """Reads posting texts of career sitemap pages for role fit (#105).

    Respects robots.txt per host and returns ``None`` when a page is blocked,
    fails or carries no posting text. Nothing is kept beyond the call.
    """

    def __init__(self, fetcher: Fetcher) -> None:
        self.fetcher = fetcher
        self._robots: dict[str, RobotFileParser] = {}

    def __call__(self, url: str) -> str | None:
        try:
            return self.read(url)
        except FetchError:
            return None

    def read(self, url: str) -> str | None:
        """Like calling the reader, but a failed request raises ``FetchError`` (#219)."""
        host = urlsplit(url).netloc.lower()
        if host not in self._robots:
            self._robots[host] = _robots(self.fetcher, url)
        if not self._robots[host].can_fetch(USER_AGENT, url):
            return None
        page = self.fetcher.get(url).decode("utf-8", "replace")
        return posting_text(page) or None


@dataclass
class _Collector:
    """Reads the sources of one run; ``budget`` is what is left of the run's page cap."""

    step: SitemapStep
    fetcher: Fetcher
    today: date
    known_keys: set[str]
    exclusions: list[Rule]
    max_pages: int
    budget: int

    def _fail(self, source: Source, kind: str, notice: str) -> None:
        self.step.errors[kind] += 1
        self.step.failed[source.source_id] = kind
        self.step.notices.append(notice)

    def _addresses(self, source: Source) -> list[str]:
        """The source's page addresses; empty, with the reason noted, if it fails."""
        try:
            robots = _robots(self.fetcher, source.address)
            if not robots.can_fetch(USER_AGENT, source.address):
                self._fail(source, "sitemap-blocked", NOTICE_BLOCKED)
                return []
            addresses, complete = page_addresses(
                self.fetcher, source.address, robots, source.path_pattern
            )
        except TimeLimitReached:
            raise
        except (FetchError, ValueError, ElementTree.ParseError):
            self._fail(source, "sitemap-unreadable", NOTICE_FAILED)
            return []
        if not complete:
            self.step.notices.append(NOTICE_NOT_COVERED)
        return addresses

    def _posting(self, source: Source, address: str) -> Posting:
        html = self.fetcher.get(address).decode("utf-8", "replace")
        self.step.pages_fetched += 1
        title, location = parse_page(html)
        return Posting(
            posting_key=address,
            source_id=source.source_id,
            title=title,
            employer=source.name or "",
            url=address,
            location=location,
            found_on=self.today,
        )

    def _pages(self, source: Source, addresses: list[str]) -> None:
        # Pages that fail in every run have a limit of their own per source;
        # otherwise they would keep the new pages after them, and the sites
        # after this one, waiting (#381).
        failures = self.max_pages
        for address in addresses:
            if self.budget <= 0 or failures <= 0:
                self.step.pending += 1
                continue
            try:
                posting = self._posting(source, address)
            except TimeLimitReached:
                self.step.pending += 1
                self.budget -= 1
                continue
            except (FetchError, ValueError, ValidationError):
                failures -= 1
                self.step.errors["posting-page-unreadable"] += 1
                if failures <= 0:
                    self.step.failed[source.source_id] = "posting-page-unreadable"
                continue
            self.budget -= 1
            self.known_keys.add(address)
            self.step.postings.append(posting)

    def read(self, source: Source) -> None:
        try:
            addresses = self._addresses(source)
        except TimeLimitReached:
            return
        self.step.sources += 1
        self.step.attempted.add(source.source_id)
        new = [a for a in addresses if a not in self.known_keys]
        kept = [a for a in new if not excluded(a, self.exclusions)]
        self.step.pages_skipped += len(new) - len(kept)
        self._pages(source, kept)


def collect(
    sources: Iterable[Source],
    known_keys: set[str],
    fetcher: Fetcher,
    today: date,
    max_pages: int = DEFAULT_MAX_PAGES,
    rules: Iterable[Rule] = (),
) -> SitemapStep:
    """Read every career sitemap and fetch new posting pages up to the cap."""
    step = SitemapStep()
    collector = _Collector(
        step, fetcher, today, known_keys, exclusion_rules(rules), max_pages, max_pages
    )
    for source in sources:
        if source.type is not SourceType.CAREER_SITEMAP or source.name is None:
            continue
        if not DEADLINE.expired():
            collector.read(source)
    if step.pending:
        step.notices.append(NOTICE_CAP)
    if step.errors["posting-page-unreadable"]:
        step.notices.append(NOTICE_PAGES_FAILED)
    return step


def run_step(
    storage: Storage,
    today: date,
    env: Mapping[str, str],
    fetcher: Fetcher | None = None,
) -> SitemapStep:
    """Collect postings from all active career sitemaps; never fails the run."""
    max_pages = settings.value(env, settings.SITEMAP_MAX_PAGES)
    delay = settings.value(env, settings.DELAY_SECONDS)
    try:
        sources = storage.active_sources()
    except Exception:
        step = SitemapStep()
        step.errors["source-register-unreadable"] += 1
        return step
    try:
        rules = storage.active_rules()
    except Exception:
        rules = []
    return collect(
        sources,
        storage.known_posting_keys(),
        fetcher or UrlFetcher(delay_seconds=delay),
        today,
        max_pages=max(0, max_pages),
        rules=rules,
    )
