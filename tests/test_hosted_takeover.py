"""Taking over a downloaded Klarflux sheet into the hosted application."""

import io
from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook
from pydantic import BaseModel

from klarflux.hosted import public_demo, takeover
from klarflux.hosted.database import Database
from klarflux.hosted.records import HostedStorage
from klarflux.hosted.web import AUTH_HEADER
from klarflux.models import PostingVerdict, Verdict
from klarflux.sheets import TABS, columns, to_row
from tests.factories import DAY, posting, rule, run, source
from tests.test_hosted_web import ANNA, FORM, KEY, OTHER, client, database, shortlisted

__all__ = ["client", "database"]


def verdict(key: str = KEY, on: date = DAY, **overrides: Any) -> PostingVerdict:
    values = {"posting_key": key, "given_on": on, "verdict": Verdict.DISMISS, "taken_over_on": on}
    return PostingVerdict.model_validate(values | overrides)


def sheet_file(records: dict[str, list[BaseModel]], extra: dict[str, list[list[Any]]]) -> bytes:
    """A spreadsheet file as Google Sheets exports the Klarflux sheet."""
    book = Workbook()
    del book[book.sheetnames[0]]
    for tab, rows in records.items():
        sheet = book.create_sheet(tab)
        sheet.append(columns(TABS[tab]))
        for record in rows:
            sheet.append([cell if cell != "" else None for cell in to_row(record)])
        for row in extra.get(tab, []):
            sheet.append(row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


RECORDS: dict[str, list[BaseModel]] = {
    "sources": [source()],
    "rules": [rule()],
    "postings": [posting(), posting(posting_key=OTHER, url=OTHER, title="Owner")],
    "runs": [run()],
    "verdicts": [verdict(reason="too much travel")],
    "shortlist": [shortlisted(posting_key=OTHER, url=OTHER, title="Owner")],
}


def test_the_records_of_the_file_arrive_as_they_are_in_the_sheet() -> None:
    book = takeover.read(sheet_file(RECORDS, {}))
    assert book.records == RECORDS
    assert book.invalid == {}
    assert book.counts() == {
        "postings": 2,
        "verdicts": 1,
        "application_events": 0,
        "rules": 1,
        "no_gos": 0,
        "sources": 1,
    }


def test_a_row_that_cannot_be_read_is_counted_and_left_out() -> None:
    broken = ["no address", "example-alert", "", "Example AG", "not a link", "yesterday"]
    book = takeover.read(sheet_file(RECORDS, {"postings": [broken, [None, None]]}))
    assert len(book.records["postings"]) == 2
    assert book.invalid == {"postings": 1}


def test_taking_over_fills_an_empty_storage_and_can_be_repeated() -> None:
    storage = HostedStorage()
    book = takeover.read(sheet_file(RECORDS, {}))
    takeover.take_over(book, storage)
    assert takeover.held(storage) == book.counts()
    assert storage.shortlist == RECORDS["shortlist"]
    first = HostedStorage(
        **{name: list(getattr(storage, name)) for name in takeover.LISTS.values()}
    )
    takeover.take_over(book, storage)
    assert storage == first


def test_what_the_user_did_in_the_application_stays() -> None:
    own_verdict = verdict(OTHER, date(2026, 12, 30), verdict=Verdict.KEEP)
    switched_off = source(status="paused")
    storage = HostedStorage(
        stored_verdicts=[own_verdict],
        sources=[switched_off],
        shortlist=[shortlisted()],
    )
    takeover.take_over(takeover.read(sheet_file(RECORDS, {})), storage)
    assert storage.stored_verdicts == [*RECORDS["verdicts"], own_verdict]
    assert storage.sources == [switched_off]
    assert storage.shortlist == RECORDS["shortlist"]


def test_a_tab_the_file_does_not_hold_is_left_alone() -> None:
    storage = HostedStorage(rules=[rule()])
    without_rules = {tab: rows for tab, rows in RECORDS.items() if tab != "rules"}
    takeover.take_over(takeover.read(sheet_file(without_rules, {})), storage)
    assert storage.rules == [rule()]


@pytest.mark.parametrize(
    "data",
    [
        b"not a spreadsheet",
        sheet_file({"rules": [rule()]}, {}),
        b"x" * (takeover.MAX_FILE_BYTES + 1),
    ],
)
def test_another_file_is_refused(data: bytes) -> None:
    with pytest.raises(takeover.NotASheetError):
        takeover.read(data)


def test_every_tab_of_the_contract_has_its_list() -> None:
    assert set(takeover.LISTS) == set(TABS)
    fields = set(HostedStorage.__dataclass_fields__)
    assert set(takeover.LISTS.values()) <= fields


def upload(client: TestClient, data: bytes) -> int:
    files = {"file": ("klarflux.xlsx", data, "application/octet-stream")}
    return client.post("/takeover/upload", files=files, headers=FORM).status_code


def test_the_page_shows_the_counts_before_anything_is_taken_over(
    client: TestClient, database: Database
) -> None:
    assert 'href="/takeover"' in client.get("/runs", headers=ANNA).text
    assert "Tabelle hochladen" in client.get("/takeover", headers=ANNA).text
    assert upload(client, sheet_file(RECORDS, {"postings": [["broken"]]})) == 200
    page = client.get("/takeover", headers=ANNA).text
    assert "<td>Stellen</td><td>2</td><td>3</td>" in page
    assert "1 Zeilen der Datei ließen sich nicht lesen" in page
    user = database.invited_user("anna@example.com")
    assert user is not None
    assert database.load(user)[0].stored_verdicts == []


def test_confirming_takes_the_records_over(client: TestClient, database: Database) -> None:
    upload(client, sheet_file(RECORDS, {}))
    response = client.post("/takeover/confirm", headers=FORM, follow_redirects=False)
    assert response.headers["location"] == "/"
    user = database.invited_user("anna@example.com")
    assert user is not None
    storage = database.load(user)[0]
    assert storage.stored_verdicts == RECORDS["verdicts"]
    assert len(storage.postings) == 3
    assert "Tabelle hochladen" in client.get("/takeover", headers=ANNA).text
    assert client.post("/takeover/confirm", headers=FORM).status_code == 400


def test_a_discarded_file_changes_nothing(client: TestClient, database: Database) -> None:
    upload(client, sheet_file(RECORDS, {}))
    client.post("/takeover/discard", headers=FORM)
    assert client.post("/takeover/confirm", headers=FORM).status_code == 400


def test_the_file_of_one_user_is_not_offered_to_another(client: TestClient) -> None:
    upload(client, sheet_file(RECORDS, {}))
    ben = {"origin": "http://testserver", AUTH_HEADER: "ben@example.com"}
    assert "Tabelle hochladen" in client.get("/takeover", headers=ben).text
    assert client.post("/takeover/confirm", headers=ben).status_code == 400


def test_another_file_is_refused_on_the_page(client: TestClient) -> None:
    assert upload(client, b"not a spreadsheet") == 400


def test_the_demo_takes_nothing_over() -> None:
    demo = TestClient(public_demo.app())
    assert "erfunden" in demo.get("/takeover").text
    files = {"file": ("klarflux.xlsx", sheet_file(RECORDS, {}), "application/octet-stream")}
    headers = {"origin": "http://testserver"}
    assert demo.post("/takeover/upload", files=files, headers=headers).status_code == 404
