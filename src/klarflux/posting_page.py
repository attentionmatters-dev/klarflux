"""Title, location and text of a career site's posting page (#104, #105).

The page's structured data (JSON-LD, type JobPosting) comes first, then its
title and description. Nothing is fetched here.
"""

from __future__ import annotations

import html as html_lib
import json
import re
from collections.abc import Iterable
from html.parser import HTMLParser

from klarflux.sanitize import clean_text

MAX_POSTING_TEXT = 40_000
"""Characters kept of a posting text, so that even long postings are read whole. How much
of it a model step gets is set in ``klarflux.batching`` (``Call.max_text``)."""


class _PageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.title = ""
        self.og_title = ""
        self.description = ""
        self.h1 = ""
        self.json_ld: list[str] = []
        self._in: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {k: v or "" for k, v in attrs}
        if tag == "meta":
            key = values.get("property") or values.get("name")
            if key == "og:title":
                self.og_title = values.get("content", "")
            elif key == "description":
                self.description = values.get("content", "")
        elif tag in ("title", "h1") and not getattr(self, tag):
            self._in = tag
        elif tag == "script" and (values.get("type") or "").lower() == "application/ld+json":
            self._in = "script"
            self.json_ld.append("")

    def handle_endtag(self, tag: str) -> None:
        if tag == self._in:
            self._in = None

    def handle_data(self, data: str) -> None:
        if self._in == "title":
            self.title += data
        elif self._in == "h1":
            self.h1 += data
        elif self._in == "script":
            self.json_ld[-1] += data


LOCATION = re.compile(r"Standort:\s*([^✓|\n]+)")


def _clean(value: object) -> str:
    return " ".join(value.split()) if isinstance(value, str) else ""


def _job_postings(node: object) -> Iterable[dict[str, object]]:
    """Every object of type JobPosting in a JSON-LD document, also inside @graph."""
    if isinstance(node, list):
        for item in node:
            yield from _job_postings(item)
    elif isinstance(node, dict):
        kind = node.get("@type")
        kinds = kind if isinstance(kind, list) else [kind]
        if "JobPosting" in kinds:
            yield node
        yield from _job_postings(node.get("@graph"))


def _locality(job: dict[str, object]) -> str:
    places = job.get("jobLocation")
    localities: list[str] = []
    for place in places if isinstance(places, list) else [places]:
        address = place.get("address") if isinstance(place, dict) else None
        name = _clean(address.get("addressLocality")) if isinstance(address, dict) else ""
        if name and name not in localities:
            localities.append(name)
    return ", ".join(localities)


def _structured(blocks: Iterable[str]) -> tuple[str, str]:
    """Title and location from the first JobPosting in the page's JSON-LD, if any."""
    for block in blocks:
        try:
            document = json.loads(block)
        except ValueError:
            continue
        for job in _job_postings(document):
            title = _clean(job.get("title"))
            if title:
                return title, _locality(job)
    return "", ""


class _TextParser(HTMLParser):
    """Collects the visible text of an HTML fragment, one space between elements."""

    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        self.parts.append(" ")

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def _plain(fragment: str) -> str:
    parser = _TextParser()
    parser.feed(html_lib.unescape(fragment))
    parser.close()
    return "".join(parser.parts)


def posting_text(html: str) -> str:
    """The posting text from the page's JobPosting data, plain and shortened; '' if none."""
    parser = _PageParser()
    parser.feed(html)
    for block in parser.json_ld:
        try:
            document = json.loads(block)
        except ValueError:
            continue
        for job in _job_postings(document):
            description = job.get("description")
            if isinstance(description, str):
                text = clean_text(_plain(description), MAX_POSTING_TEXT)
                if text:
                    return text
    return ""


def parse_page(html: str) -> tuple[str, str | None]:
    """Title and location of a posting page; raises ValueError without a title."""
    parser = _PageParser()
    parser.feed(html)
    title, location = _structured(parser.json_ld)
    if not title:
        title = " ".join((parser.og_title or parser.h1 or parser.title).split())
    if not title:
        raise ValueError("no title on the page")
    if not location:
        match = LOCATION.search(parser.description)
        location = " ".join(match.group(1).split()) if match else ""
    return title, location or None
