"""Fitting postings that were sorted out or never read (#381). Synthetic data only (ADR-0011)."""

from __future__ import annotations

import json
from datetime import date
from typing import Any

import pytest

from klarflux.ats_board import _place, parse_greenhouse, parse_personio, parse_recruitee
from klarflux.career_sitemap import NOTICE_NOT_COVERED
from klarflux.career_sitemap import collect as collect_pages
from klarflux.drive_times import look_up, presence_limit
from klarflux.exclusions import excluded, listing_work_mode, location_conflict, workplaces
from klarflux.fetching import FetchError
from klarflux.models import CheckResult, LookupResult, Source
from klarflux.must_have_facts import Facts, WorkMode, compare
from klarflux.places import split_places
from klarflux.role_fit import run_step as judge_fit
from klarflux.route_service import GEOCODE_URL, RouteService
from klarflux.storage import InMemoryStorage
from tests import test_alert_texts as alerts
from tests import test_drive_times as drive
from tests import test_exclusions as rules
from tests import test_role_fit as fit
from tests.factories import posting
from tests.fake_model import FakeModel
from tests.test_career_sitemap import FakeFetcher, page, source, urlset

DAY = date(2026, 12, 30)
FAR = drive.row("Fernstadt", drive.FAR_AT)
NEAR = drive.row("Nahstadt", drive.NEAR_AT, 50)


# Several offices


@pytest.mark.parametrize(
    ("location", "places"),
    [
        ("Fernstadt, Nahstadt (Hybrid)", ["Fernstadt", "Nahstadt"]),
        ("Fernstadt oder Nahstadt / Fernstadt", ["Fernstadt", "Nahstadt"]),
        ("Deutschland (Fernstadt, Nahstadt)", ["Fernstadt", "Nahstadt"]),
        ("Fernstadt, Bayern, Deutschland", ["Fernstadt, Bayern, Deutschland"]),
        ("Frankfurt/Main", ["Frankfurt/Main"]),
        ("(Hybrid)", []),
    ],
)
def test_split_places(location: str, places: list[str]) -> None:
    assert split_places(location) == places


@pytest.mark.parametrize(
    ("rows", "expected"),
    [
        ((FAR, NEAR), CheckResult.CLEAR),
        ((FAR,), CheckResult.UNCLEAR),
        ((FAR, drive.row("Nahstadt", drive.FAR_AT)), CheckResult.CONFLICT),
        ((FAR, drive.row("Nahstadt", None)), CheckResult.CONFLICT),
        ((drive.row("Fernstadt", None), drive.row("Nahstadt", drive.FAR_AT)), CheckResult.UNCLEAR),
    ],
)
def test_one_near_office_is_enough(rows: Any, expected: CheckResult) -> None:
    answer = drive.nearby(*rows)
    facts = Facts(id=1, work_mode=WorkMode.HYBRID, workplace="Fernstadt, Nahstadt")
    listed = posting(location="Fernstadt")
    assert compare(facts, [drive.presence()], listed, answer).result is expected
    found = location_conflict(
        posting(location="Fernstadt, Nahstadt"), [drive.presence()], nearby=answer
    )
    assert (found is not None) == (expected is CheckResult.CONFLICT)


def test_each_office_is_looked_up() -> None:
    items = [posting(location="Fernstadt, Nahstadt (Hybrid)")]
    service = drive.FakeService({"Fernstadt": drive.FAR_AT, "Nahstadt": drive.NEAR_AT})
    answer = drive.nearby()
    look_up(service, answer, workplaces(items), DAY, 10)
    assert service.located == ["Fernstadt", "Nahstadt"]
    assert answer("Fernstadt, Nahstadt") is True
    assert presence_limit([drive.presence()]) is not None


def test_a_place_is_searched_near_home_and_a_fallback_match_is_not_the_place() -> None:
    feature = {"geometry": {"coordinates": [8.0, 48.3]}, "properties": {"match_type": "exact"}}
    fetcher = drive.FakeFetcher({GEOCODE_URL: {"features": [feature]}})
    assert RouteService(fetcher).locate("Neustadt", drive.HOME_AT) == (48.3, 8.0)
    assert "focus.point.lat=48.0&focus.point.lon=8.0" in fetcher.urls[0]
    feature["properties"] = {"match_type": "fallback"}
    assert RouteService(fetcher).locate("Neustadt", drive.HOME_AT) is None


# Remote work


def test_a_text_that_says_remote_settles_the_place() -> None:
    unclear = rules.check(1, CheckResult.UNCLEAR)
    remote = unclear.model_copy(update={"work_mode": "remote"})
    listed = [rules.item(1, "Fernstadt")]
    assert excluded(listed, [remote], [rules.presence()]) == {}
    assert excluded(listed, [unclear], [rules.presence()]) != {}


@pytest.mark.parametrize("location", ["Berlin, Home-Office", "Home-Office, Deutschland"])
def test_home_office_with_a_hyphen_is_remote(location: str) -> None:
    assert listing_work_mode(location) is WorkMode.REMOTE
    assert location_conflict(rules.item(1, location), [rules.presence()]) is None


# Career sitemaps


def site(name: str) -> Source:
    return source(source_id=name, name=name, address=f"https://{name}.example.com/jobs.xml")


def sitemap(kind: str, *addresses: str) -> bytes:
    outer, inner = ("sitemapindex", "sitemap") if kind == "index" else ("urlset", "url")
    entries = "".join(f"<{inner}><loc>{a}</loc></{inner}>" for a in addresses)
    space = "http://www.sitemaps.org/schemas/sitemap/0.9"
    return f'<{outer} xmlns="{space}">{entries}</{outer}>'.encode()


def test_a_site_whose_pages_always_fail_does_not_block_the_next_one() -> None:
    blocked = [f"https://one.example.com/job/{n}" for n in range(3)]
    fetcher = FakeFetcher(
        {
            "https://one.example.com/jobs.xml": sitemap("urls", *blocked),
            **{address: FetchError("blocked", 403) for address in blocked},
            "https://two.example.com/jobs.xml": sitemap("urls", "https://two.example.com/job/1"),
            "https://two.example.com/job/1": page("Product Owner"),
        }
    )
    step = collect_pages([site("one"), site("two")], set(), fetcher, DAY, max_pages=2)
    assert [p.source_id for p in step.postings] == ["two"]
    assert step.failed == {"one": "posting-page-unreadable"}


def test_pages_with_www_belong_to_the_site() -> None:
    address = "https://www.one.example.com/job/1"
    fetcher = FakeFetcher(
        {
            "https://one.example.com/jobs.xml": sitemap("urls", address),
            address: page("Product Owner"),
        }
    )
    step = collect_pages([site("one")], set(), fetcher, DAY)
    assert [p.posting_key for p in step.postings] == [address]
    assert step.notices == []


def test_the_job_sitemap_is_read_first_and_unread_parts_are_reported() -> None:
    base = "https://one.example.com"
    others = [f"{base}/part-{n}.xml" for n in range(11)]
    index = f"{base}/jobs.xml"
    answers: dict[str, bytes | FetchError] = {a: urlset() for a in others}
    answers[index] = sitemap("index", *others, f"{base}/stellen.xml")
    answers[f"{base}/stellen.xml"] = sitemap("urls", f"{base}/job/1")
    answers[f"{base}/job/1"] = page("Product Owner")
    step = collect_pages([site("one")], set(), FakeFetcher(answers), DAY)
    assert (len(step.postings), step.notices) == (1, [])
    answers[index] = sitemap("index", *others)
    step = collect_pages([site("one")], set(), FakeFetcher(answers), DAY)
    assert step.notices == [NOTICE_NOT_COVERED]


def test_a_sitemap_with_pages_of_another_site_only_is_reported() -> None:
    fetcher = FakeFetcher(
        {"https://one.example.com/jobs.xml": sitemap("urls", "https://jobs.example.org/1")}
    )
    assert collect_pages([site("one")], set(), fetcher, DAY).notices == [NOTICE_NOT_COVERED]


# Texts for alert postings


@pytest.mark.parametrize(
    ("alert", "listed", "result"),
    [
        ("Berlin", "Pittsburgh, United States", LookupResult.NO_BOARD),
        ("Kleinstadt, Deutschland", "Kleinstadt", LookupResult.FOUND),
        ("München", "Munich", LookupResult.FOUND),
        ("Deutschland", "Pittsburgh, United States", LookupResult.FOUND),
    ],
)
def test_a_board_in_another_country_is_another_company(
    alert: str, listed: str, result: LookupResult
) -> None:
    answers = alerts.board("exampleanalytics", "Product Manager")
    ((address, body),) = answers.items()
    jobs = json.loads(body if isinstance(body, bytes) else b"")
    jobs["jobs"][0]["location"]["name"] = listed
    storage = alerts.store(alerts.alert_posting(location=alert))
    alerts.step(storage, alerts.FakeFetcher({address: json.dumps(jobs).encode()}))
    assert [found.result for found in storage.alert_lookups()] == [result]


# Role fit


def test_pages_that_are_gone_do_not_use_up_the_role_fit_limit() -> None:
    items = fit.postings(3)
    gone = {items[-1].url, items[-2].url}
    store = InMemoryStorage(sources=[fit.SITEMAP_SOURCE], postings=items)
    env = fit.ENV | {"KLARFLUX_ROLE_FIT_MAX_POSTINGS": "1"}

    def reader(_: Source, url: str) -> str | None:
        return None if url in gone else "Synthetic posting text."

    step = judge_fit(store, DAY, env, lambda _: fit.document(), lambda: FakeModel(), reader)
    assert store.role_fit_keys() == {items[0].posting_key}
    assert (step.without_text, step.notices) == (2, [])


# Further places a job board lists beside the first one


def test_personio_and_recruitee_postings_keep_their_further_places() -> None:
    feed = (
        b"<workzag-jobs><position><id>1</id><name>Architect</name><office>Wien</office>"
        b"<additionalOffices><office>Berlin</office><office>Wien</office></additionalOffices>"
        b"</position></workzag-jobs>"
    )
    offer = {
        "title": "Architect",
        "careers_url": "https://example.recruitee.com/o/architect",
        "location": "Wien, Wien, Austria",
        "locations": [
            {"city": "Wien", "state": "Wien", "country": "Austria"},
            {"city": "Berlin", "state": None, "country": "Germany"},
        ],
    }
    (personio,) = parse_personio(feed)
    (recruitee,) = parse_recruitee(json.dumps({"offers": [offer]}).encode())
    assert (personio.location, personio.other_locations) == ("Wien", ("Berlin",))
    assert recruitee.other_locations == ("Berlin, Germany",)
    assert _place(personio, ("berlin",)) == (True, "Berlin")
    assert _place(recruitee, ("berlin",)) == (True, "Berlin, Germany")


def test_greenhouse_names_all_places_in_one_text() -> None:
    job = {
        "title": "Architect",
        "absolute_url": "https://boards.greenhouse.io/example/jobs/1",
        "location": {"name": "Wien; Berlin"},
    }
    (found,) = parse_greenhouse(json.dumps({"jobs": [job]}).encode())
    assert _place(found, ("berlin",))[0]
    assert not _place(found, ("hamburg",))[0]
