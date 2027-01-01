"""The hosted application with an invented user, for looking at it locally.

Start it with ``uv run uvicorn --factory klarflux.hosted.demo:demo_app``. Nothing
is kept: the database lives in memory and holds synthetic records only (ADR-0011).
"""

from datetime import UTC, date, datetime, timedelta

from fastapi import FastAPI
from sqlalchemy import create_engine
from sqlalchemy.pool import QueuePool

from klarflux.hosted.database import Database
from klarflux.hosted.records import CvEntry, CvStatus, EmployerCheck, HostedStorage, Reputation
from klarflux.hosted.web import Config, create_app
from klarflux.models import (
    Posting,
    RoleFit,
    Run,
    RunStatus,
    RunTrigger,
    ShortlistItem,
    SortedOutItem,
    Source,
    SourceStatus,
    SourceType,
    TriageItem,
)
from klarflux.storage import InMemoryStorage

USER = "erika@example.com"
SITE = "https://jobs.example.com"

SHORTLIST = [
    (
        "Product Owner KI-Assistenz",
        "Feldmark Digital GmbH",
        "Düsseldorf, 2 Tage vor Ort",
        "Passt zum Suchprofil: Produktverantwortung für ein KI-Produkt, kein Programmierkern.",
        False,
    ),
    (
        "Customer Success Lead",
        "Tonspur AI GmbH",
        "remote",
        "Passt über die Wildcard: Die Firma baut ein KI-Produkt. Offen ist der Reiseanteil.",
        True,
    ),
    (
        "Senior Projektmanager Kundenprojekte",
        "Bergfried Consulting",
        "Essen, hybrid",
        "Grenzfall, deshalb gezeigt: 30 % Reise genannt, die Grenze liegt bei 25 %.",
        False,
    ),
]
TITLE_ONLY = [("AI Solutions Consultant", "Lumenwerk AG", "remote")]
SORTED_OUT = [
    ("Senior Backend Engineer", "Nordkante Software GmbH", "Technische Rolle mit Senior im Titel."),
    ("Vertriebsleiter Außendienst", "Kornfeld Maschinenbau", "70 % Reise, die Grenze ist 25 %."),
]


CV = [
    (
        "Feldrain Software GmbH · Product Owner",
        "2021 bis heute",
        "Verantwortet ein Portal für Handwerksbetriebe mit 40.000 Nutzern. Hat mit dem "
        "Entwicklungsteam einen KI-Assistenten für Angebote eingeführt und die Priorisierung "
        "mit Vertrieb und Support abgestimmt.",
        CvStatus.CONFIRMED,
    ),
    (
        "Lindenhof Beratung · Projektmanagerin",
        "2016 bis 2021",
        "Hat Einführungsprojekte für Mittelständler geleitet, mit Budgets bis 800.000 Euro "
        "und Teams von bis zu zwölf Personen. Ansprechpartnerin der Geschäftsführung.",
        CvStatus.CONFIRMED,
    ),
    (
        "Stadtwerke Beispielstadt · Werkstudentin Kundenservice",
        "2014 bis 2016",
        "Hat Kundenanfragen beantwortet und die Umstellung auf ein neues Ticketsystem begleitet.",
        CvStatus.PROPOSED,
    ),
]


def _sources(today: date) -> list[Source]:
    rows = [
        ("himalayas-de", SourceType.PORTAL, "himalayas:DE", "Himalayas", SourceStatus.ACTIVE),
        (
            "lever-example",
            SourceType.ATS_BOARD,
            "lever:example",
            "Beispiel AG",
            SourceStatus.PAUSED,
        ),
        ("alerts", SourceType.EMAIL_ALERT, "klarflux/alerts", "Job-Alerts", SourceStatus.ACTIVE),
    ]
    return [
        Source(source_id=i, type=t, address=a, name=n, status=s, added_on=today, changed_on=today)
        for i, t, a, n, s in rows
    ]


def _fill(storage: InMemoryStorage, today: date) -> None:
    yesterday = today - timedelta(days=1)
    storage.append_sources(_sources(today))
    for rank, (title, employer, place, reason, wildcard) in enumerate(SHORTLIST, start=1):
        url = f"{SITE}/{rank}"
        storage.append_postings(
            [
                Posting(
                    posting_key=url,
                    source_id="demo",
                    title=title,
                    employer=employer,
                    url=url,
                    location=place,
                    found_on=today,
                )
            ]
        )
        storage.shortlist.append(
            ShortlistItem(
                rank=rank,
                fit=RoleFit.FITS,
                title=title,
                employer=employer,
                location=place,
                reason=reason,
                url=url,
                found_on=today,
                posting_key=url,
                wildcard=wildcard,
            )
        )
    for number, (title, employer, place) in enumerate(TITLE_ONLY, start=10):
        url = f"{SITE}/{number}"
        storage.append_postings(
            [
                Posting(
                    posting_key=url,
                    source_id="demo",
                    title=title,
                    employer=employer,
                    url=url,
                    location=place,
                    found_on=yesterday,
                )
            ]
        )
        storage.title_triage.append(
            TriageItem(
                title=title,
                employer=employer,
                location=place,
                url=url,
                found_on=yesterday,
                posting_key=url,
            )
        )
    for number, (title, employer, reason) in enumerate(SORTED_OUT, start=20):
        url = f"{SITE}/{number}"
        storage.sorted_out.append(
            SortedOutItem(
                title=title,
                employer=employer,
                reason=reason,
                url=url,
                found_on=today,
                posting_key=url,
                exclusion="demo",
            )
        )
    if isinstance(storage, HostedStorage):
        storage.cv_entries[:] = [
            CvEntry(
                number=n,
                station=station,
                period=period,
                experience=text,
                status=status,
                changed_on=today,
            )
            for n, (station, period, text, status) in enumerate(CV, start=1)
        ]
    started = datetime.combine(today, datetime.min.time(), tzinfo=UTC) + timedelta(hours=6)
    storage.append_run(
        Run(
            run_id="demo-run",
            trigger=RunTrigger.SCHEDULED,
            started_at=started,
            finished_at=started + timedelta(minutes=2),
            status=RunStatus.SUCCEEDED,
            sources_queried=4,
            postings_found=6,
            postings_new=6,
            postings_filtered=2,
            filtered_by_rule={"demo": 2},
            shortlist_entries=3,
        )
    )


class DemoResearcher:
    """An invented employer check, so that the demo calls no model."""

    def check(self, employer: str, location: str | None, today: date) -> EmployerCheck:
        return EmployerCheck(
            employer=employer,
            checked_on=today,
            reputation=Reputation.CRITICAL_VOICES,
            summary=(
                "Erfundenes Beispiel: auf einer Plattform 3,6 von 5 bei 84 Bewertungen, "
                "auf einer zweiten keine Daten. Wiederkehrende Kritik an der Führung, "
                "gelobt werden Kollegen und flexible Arbeitszeiten."
            ),
            links=("https://reviews.example.com/profile",),
        )


def memory_database() -> Database:
    # The records live in one connection. The pool lends it to one request at a time;
    # shared between requests (StaticPool) their statements got mixed up.
    engine = create_engine(
        "sqlite://",
        poolclass=QueuePool,
        pool_size=1,
        max_overflow=0,
        connect_args={"check_same_thread": False},
    )
    database = Database(engine)
    database.create_tables()
    return database


def fill(storage: InMemoryStorage, today: date) -> None:
    """The invented records every demo starts from."""
    _fill(storage, today)


def demo_app() -> FastAPI:
    database = memory_database()
    with database.session(database.invite(USER)) as storage:
        _fill(storage, date.today())
    return create_app(Config(database, dev_user=USER, researcher=DemoResearcher()))
