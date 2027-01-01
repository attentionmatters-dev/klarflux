"""The CV in the hosted application: split, corrected, and used only once confirmed."""

import io
from datetime import date

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter

from klarflux.ai import ModelError
from klarflux.hosted import cv
from klarflux.hosted.cv import Draft
from klarflux.hosted.database import Database
from klarflux.hosted.demo import memory_database
from klarflux.hosted.records import CvStatus, HostedStorage
from klarflux.hosted.web import AUTH_HEADER, Config, create_app

TODAY = date(2027, 1, 4)
ANNA = {AUTH_HEADER: "anna@example.com"}
FORM = {"origin": "http://testserver", **ANNA}
DRAFTS = [
    Draft("Example Analytics GmbH · Product Manager", "2020 bis heute", "Led the roadmap."),
    Draft("Sample Consulting · Consultant", "2015 bis 2020", "Ran client projects."),
]


class FixedSplitter:
    def __init__(self, drafts: list[Draft] | None = None) -> None:
        self.drafts = DRAFTS if drafts is None else drafts
        self.texts: list[str] = []

    def split(self, text: str) -> list[Draft]:
        self.texts.append(text)
        return self.drafts


class FailingSplitter:
    def split(self, text: str) -> list[Draft]:
        raise ModelError("unavailable")


def pdf(text: str = "Product Manager at Example Analytics") -> bytes:
    """A one-page PDF with a line of text, built by hand: pypdf writes no text."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R"
        b" /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(b"%d 0 obj\n" % number + body + b"\nendobj\n")
    start = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1))
    for offset in offsets:
        out.write(b"%010d 00000 n \n" % offset)
    out.write(b"trailer\n<< /Size %d /Root 1 0 R >>\n" % (len(objects) + 1))
    out.write(b"startxref\n%d\n%%%%EOF\n" % start)
    return out.getvalue()


def app(splitter: cv.Splitter | None) -> tuple[Database, TestClient]:
    database = memory_database()
    database.invite("anna@example.com")
    config = Config(database, today=lambda: TODAY, splitter=splitter)
    return database, TestClient(create_app(config))


def entries(database: Database) -> list[tuple[str, CvStatus]]:
    user = database.invited_user("anna@example.com")
    assert user is not None
    storage, _ = database.load(user)
    return [(e.station, e.status) for e in storage.cv_entries]


def upload(client: TestClient, data: bytes) -> int:
    files = {"file": ("cv.pdf", data, "application/pdf")}
    return client.post("/cv/upload", files=files, headers=FORM).status_code


def test_the_text_of_a_pdf_is_read() -> None:
    assert "Example Analytics" in cv.pdf_text(pdf())


@pytest.mark.parametrize("data", [b"", b"not a pdf", b"x" * (cv.MAX_PDF_BYTES + 1)])
def test_an_unusable_file_is_refused(data: bytes) -> None:
    with pytest.raises(ValueError):
        cv.pdf_text(data)


def test_a_pdf_without_text_is_refused() -> None:
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    out = io.BytesIO()
    writer.write(out)
    with pytest.raises(ValueError):
        cv.pdf_text(out.getvalue())


def test_an_uploaded_cv_is_shown_as_proposals_and_nothing_is_confirmed() -> None:
    splitter = FixedSplitter()
    database, client = app(splitter)
    assert upload(client, pdf()) == 200
    assert "Example Analytics" in splitter.texts[0]
    assert entries(database) == [(d.station, CvStatus.PROPOSED) for d in DRAFTS]
    page = client.get("/cv", headers=ANNA).text
    assert "Vorschlag, noch nicht bestätigt" in page
    storage = HostedStorage(cv_entries=database.load(1)[0].cv_entries)
    assert cv.confirmed(storage) == []


def test_the_user_confirms_corrects_and_removes() -> None:
    database, client = app(FixedSplitter())
    upload(client, pdf())
    client.post("/cv/decision", data={"number": 1, "decision": "confirm"}, headers=FORM)
    form = {"number": 2, "station": "Sample Consulting · Senior Consultant", "experience": "Led."}
    client.post("/cv/correct", data=form, headers=FORM)
    assert entries(database) == [
        (DRAFTS[0].station, CvStatus.CONFIRMED),
        ("Sample Consulting · Senior Consultant", CvStatus.CONFIRMED),
    ]
    client.post("/cv/decision", data={"number": 2, "decision": "remove"}, headers=FORM)
    page = client.get("/cv", headers=ANNA).text
    assert "Senior Consultant" not in page
    assert "Example Analytics" in page


def test_a_new_upload_keeps_what_was_confirmed() -> None:
    database, client = app(FixedSplitter())
    upload(client, pdf())
    client.post("/cv/decision", data={"number": 1, "decision": "confirm"}, headers=FORM)
    upload(client, pdf())
    assert entries(database) == [
        (DRAFTS[0].station, CvStatus.CONFIRMED),
        (DRAFTS[0].station, CvStatus.PROPOSED),
        (DRAFTS[1].station, CvStatus.PROPOSED),
    ]


@pytest.mark.parametrize(
    "form",
    [
        {"number": 9, "decision": "confirm"},
        {"number": 1, "decision": "something"},
    ],
)
def test_an_unknown_entry_or_decision_is_refused(form: dict[str, object]) -> None:
    _, client = app(FixedSplitter())
    upload(client, pdf())
    assert client.post("/cv/decision", data=form, headers=FORM).status_code == 400


def test_a_failed_split_or_file_changes_nothing() -> None:
    database, client = app(FailingSplitter())
    assert upload(client, pdf()) == 400
    assert upload(client, b"not a pdf") == 400
    assert entries(database) == []
    database, client = app(FixedSplitter([]))
    assert upload(client, pdf()) == 400


def test_uploads_are_limited_per_day_because_each_one_is_a_paid_call() -> None:
    splitter = FixedSplitter()
    _, client = app(splitter)
    codes = [upload(client, pdf()) for _ in range(6)]
    assert codes == [200] * 5 + [429]
    assert len(splitter.texts) == 5
    assert upload(client, b"not a pdf") == 429


def test_without_a_splitter_there_is_no_upload() -> None:
    _, client = app(None)
    assert "Hochladen und zerlegen" not in client.get("/cv", headers=ANNA).text
    assert upload(client, pdf()) == 404


def test_the_demo_shows_a_split_cv_and_takes_no_upload() -> None:
    from klarflux.hosted import public_demo

    client = TestClient(public_demo.app(), base_url="https://demo.example.com")
    page = client.get("/cv").text
    assert "Feldrain Software GmbH" in page
    assert "Vorschlag, noch nicht bestätigt" in page
    assert 'action="/cv/upload"' not in page
    files = {"file": ("cv.pdf", pdf(), "application/pdf")}
    origin = {"origin": "https://demo.example.com"}
    assert client.post("/cv/upload", files=files, headers=origin).status_code == 404
