"""Page addresses from sitemap files, also through a sitemap index (#104, #381)."""

from __future__ import annotations

import re
from fnmatch import fnmatchcase
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser
from xml.etree import ElementTree

from klarflux.fetching import USER_AGENT, Fetcher, same_site

MAX_CHILD_SITEMAPS = 10

TRACKING = re.compile(
    r"^(utm(_.*)?|gclid|fbclid|mc_cid|mc_eid|gh_src|lever-source|lever-origin)$", re.IGNORECASE
)


def canonical(url: str) -> str:
    """The posting key: the page address without fragment and tracking parameters.

    Other query parameters stay, sorted, because some sites identify a posting
    only by a parameter (#115).
    """
    parts = urlsplit(url.strip())
    query = sorted(
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if not TRACKING.match(key)
    )
    return urlunsplit((parts.scheme, parts.netloc.lower(), parts.path, urlencode(query), ""))


def parse_sitemap(xml: bytes) -> tuple[list[str], list[str]]:
    """Return (page addresses, child sitemap addresses); entity declarations are refused."""
    head = xml[:2048].upper()
    if b"<!DOCTYPE" in head or b"<!ENTITY" in xml.upper():
        raise ValueError("sitemaps with declarations are not read")
    root = ElementTree.fromstring(xml)
    locs = [el.text.strip() for el in root.iter() if el.tag.endswith("loc") and el.text]
    if root.tag.endswith("sitemapindex"):
        return [], locs
    return locs, []


JOB_WORDS = re.compile(r"job|career|karriere|stelle|vacanc|position", re.IGNORECASE)


def page_addresses(
    fetcher: Fetcher, address: str, robots: RobotFileParser, pattern: str | None = None
) -> tuple[list[str], bool]:
    """Page addresses of a sitemap, and whether everything that may hold jobs was read (#381).

    Child sitemaps named after jobs are read first. Parts beyond the limit count
    as missed if they are named after jobs or if the parts read gave no page.
    """
    pages, children = parse_sitemap(fetcher.get(address))
    children = [c for c in children if same_site(c, address) and robots.can_fetch(USER_AGENT, c)]
    children.sort(key=lambda child: not JOB_WORDS.search(urlsplit(child).path))
    unread = children[MAX_CHILD_SITEMAPS:]
    for child in children[:MAX_CHILD_SITEMAPS]:
        more, nested = parse_sitemap(fetcher.get(child))
        pages.extend(more)
        unread.extend(nested)
    seen: set[str] = set()
    result: list[str] = []
    for page in pages:
        key = canonical(urljoin(address, page))
        parts = urlsplit(key)
        if pattern and not fnmatchcase(parts.path, pattern):
            continue
        if same_site(key, address) and key not in seen and robots.can_fetch(USER_AGENT, key):
            seen.add(key)
            result.append(key)
    foreign = bool(pages) and not any(same_site(urljoin(address, p), address) for p in pages)
    missed = any(JOB_WORDS.search(urlsplit(child).path) for child in unread)
    return result, not (foreign or missed or (unread and not result))
