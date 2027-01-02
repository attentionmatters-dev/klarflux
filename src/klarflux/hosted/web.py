"""The web pages of the hosted application (spec *Hosted app, version 1*).

Who a visitor is comes from the platform: its sign-in passes the verified e-mail
address in a request header. The application decides whether that address is
invited and shows only that user's records.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import FastAPI, Form, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError
from starlette.middleware.base import RequestResponseEndpoint

from klarflux.ai import ModelError
from klarflux.hosted import cv, decisions, employer_check, views
from klarflux.hosted.alert_pages import PATH as ALERTS_PATH
from klarflux.hosted.alert_pages import add_alert_inbox
from klarflux.hosted.cv_pages import add_cv_pages
from klarflux.hosted.database import Database, StaleStorageError
from klarflux.hosted.profile_pages import add_profile_pages
from klarflux.hosted.records import HostedStorage, PastedText, Reputation, employer_key
from klarflux.hosted.source_pages import add_source_pages
from klarflux.hosted.takeover_pages import add_takeover_pages
from klarflux.models import ApplicationStatus, Decision
from klarflux.storage import StorageError

HERE = Path(__file__).parent
BACK = {page: page for page in ("/", "/applications", "/dismissed", "/sorted-out")}
AUTH_HEADER = "X-Auth-Request-Email"
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
)

REPUTATION_LABELS = {
    Reputation.UNREMARKABLE: "Unauffällig",
    Reputation.CRITICAL_VOICES: "Kritische Stimmen vorhanden",
    Reputation.PREDOMINANTLY_CRITICAL: "Überwiegend kritisch",
    Reputation.UNKNOWN: "Unbekannt",
}
STATUS_LABELS = {
    ApplicationStatus.QUESTION_SENT: "Frage gesendet",
    ApplicationStatus.ANSWER_RECEIVED: "Antwort erhalten",
    ApplicationStatus.APPLIED: "Beworben",
    ApplicationStatus.INTERVIEW: "Gespräch",
    ApplicationStatus.OFFER: "Angebot",
    ApplicationStatus.REJECTED: "Absage",
    ApplicationStatus.WITHDRAWN: "Zurückgezogen",
}
DECISION_LABELS = {
    Decision.APPLY: "Zum Bewerben vorgemerkt",
    Decision.APPLY_WITH_QUESTION: "Bewerben mit Frage",
    Decision.READ_FIRST: "Erst lesen",
    Decision.ASK_FIRST: "Frage notiert",
}


@dataclass(frozen=True)
class Config:
    """How the application is wired; tests replace the clock and the user."""

    database: Database
    auth_header: str = AUTH_HEADER
    dev_user: str | None = None
    """An address used instead of the header, for running locally without a sign-in."""
    version: str = "dev"
    today: Callable[[], date] = date.today
    researcher: employer_check.Researcher | None = None
    """Who checks employers; without one the pages offer no employer check."""
    splitter: cv.Splitter | None = None
    """Who splits an uploaded CV; without one the page takes no upload."""
    demo: bool = False
    """The open demo: every page says that its records are invented."""
    alerts_token: str | None = None
    alerts_user: str | None = None
    """The token of the alert export and the user its alerts belong to (``alert_pages``)."""


def same_origin(request: Request) -> bool:
    """A form must come from the application's own pages."""
    origin = request.headers.get("origin") or request.headers.get("referer")
    return origin is not None and urlsplit(origin).netloc == request.headers.get("host")


def _change(config: Config, user: int, change: Callable[[HostedStorage], None]) -> None:
    """Apply a change to the user's records; once more if someone else saved meanwhile."""
    for attempt in (1, 2):
        try:
            with config.database.session(user) as storage:
                change(storage)
            return
        except StaleStorageError:
            if attempt == 2:
                raise HTTPException(status_code=409, detail="conflict") from None
        except (StorageError, ValidationError, ValueError):
            raise HTTPException(status_code=400, detail="invalid") from None


@dataclass(frozen=True)
class Site:
    """What every route needs: the wiring and the templates."""

    config: Config
    templates: Jinja2Templates

    def user(self, request: Request) -> int:
        """The invited user behind a request; everyone else is refused."""
        address = self.config.dev_user or request.headers.get(self.config.auth_header)
        found = self.config.database.invited_user(address) if address else None
        if found is None:
            raise HTTPException(status_code=403, detail="not invited")
        return found

    def page(self, request: Request, name: str, **context: object) -> HTMLResponse:
        """Render a page from the user's records; callables are given the storage."""
        storage, _ = self.config.database.load(self.user(request))
        values = {k: v(storage) if callable(v) else v for k, v in context.items()}
        return self.templates.TemplateResponse(request, f"{name}.html", {"page": name, **values})

    def change(self, request: Request, change: Callable[[HostedStorage], None]) -> None:
        _change(self.config, self.user(request), change)


def _add_basics(app: FastAPI, site: Site) -> None:
    @app.middleware("http")
    async def guard(request: Request, call_next: RequestResponseEndpoint) -> Response:
        form = request.method == "POST" and request.url.path != ALERTS_PATH
        if form and not same_origin(request):
            return Response(status_code=403)
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = CONTENT_SECURITY_POLICY
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(HTTPException)
    async def refused(request: Request, error: HTTPException) -> HTMLResponse:
        return site.templates.TemplateResponse(
            request, "notice.html", {"status": error.status_code}, status_code=error.status_code
        )

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/version")
    def version() -> dict[str, str]:
        return {"version": site.config.version}


def _add_pages(app: FastAPI, site: Site) -> None:
    @app.get("/", response_class=HTMLResponse)
    def postings(request: Request) -> HTMLResponse:
        return site.page(
            request,
            "postings",
            entries=views.open_postings,
            checks=HostedStorage.latest_employer_checks,
            employer_key=lambda _storage: employer_key,
            reusable_days=employer_check.REUSE_DAYS,
            today=site.config.today(),
            can_check=site.config.researcher is not None,
            reputations=REPUTATION_LABELS,
            reasons=decisions.REASONS,
        )

    @app.get("/applications", response_class=HTMLResponse)
    def applications(request: Request) -> HTMLResponse:
        return site.page(
            request,
            "applications",
            rows=views.applications,
            statuses=STATUS_LABELS,
            decisions=DECISION_LABELS,
        )

    @app.get("/sorted-out", response_class=HTMLResponse)
    def sorted_out(request: Request) -> HTMLResponse:
        return site.page(request, "sorted_out", rows=views.sorted_out)

    @app.get("/postings/text", response_class=HTMLResponse)
    def paste(request: Request, posting_key: str) -> HTMLResponse:
        def entry(storage: HostedStorage) -> views.Entry:
            found = [e for e in views.open_postings(storage) if e.posting_key == posting_key]
            if not found:
                raise HTTPException(status_code=404)
            return found[0]

        return site.page(request, "paste", entry=entry)

    @app.get("/dismissed", response_class=HTMLResponse)
    def dismissed(request: Request) -> HTMLResponse:
        return site.page(request, "dismissed", rows=views.dismissed, labels=decisions.reason_labels)

    @app.get("/runs", response_class=HTMLResponse)
    def runs(request: Request) -> HTMLResponse:
        return site.page(request, "runs", rows=views.latest_runs, drives=views.drive_times)


def _add_actions(app: FastAPI, site: Site) -> None:
    today = site.config.today

    @app.post("/postings/decision")
    def decide(
        request: Request,
        posting_key: Annotated[str, Form()],
        choice: Annotated[str, Form()],
        text: Annotated[str, Form()] = "",
        back: Annotated[str, Form()] = "/",
        reason_code: Annotated[str, Form()] = "",
    ) -> RedirectResponse:
        def change(storage: HostedStorage) -> None:
            if posting_key not in views.changeable(storage):
                raise ValueError("not a posting of this user")
            verdict = views.verdict_for(choice, posting_key, text, today())
            record = decisions.record_for(storage, posting_key, choice, reason_code, text, today())
            storage.append_verdicts([verdict])
            storage.decisions.append(record)

        site.change(request, change)
        return RedirectResponse(BACK.get(back, "/"), status_code=303)

    @app.post("/postings/text")
    def apply_with_text(
        request: Request,
        posting_key: Annotated[str, Form()],
        posting_text: Annotated[str, Form()],
    ) -> RedirectResponse:
        def change(storage: HostedStorage) -> None:
            if posting_key not in {e.posting_key for e in views.open_postings(storage)}:
                raise ValueError("not an open posting")
            pasted = PastedText(posting_key=posting_key, text=posting_text, pasted_on=today())
            record = decisions.record_for(storage, posting_key, views.APPLY, "", "", today())
            storage.append_pasted_texts([pasted])
            storage.append_verdicts([views.verdict_for(views.APPLY, posting_key, "", today())])
            storage.decisions.append(record)

        site.change(request, change)
        return RedirectResponse("/applications", status_code=303)

    @app.post("/applications/event")
    def record_event(
        request: Request,
        posting_key: Annotated[str, Form()],
        status: Annotated[str, Form()],
        note: Annotated[str, Form()] = "",
    ) -> RedirectResponse:
        def change(storage: HostedStorage) -> None:
            if posting_key not in {a.posting_key for a in views.applications(storage)}:
                raise ValueError("not a kept posting")
            storage.append_application_events([views.event_for(status, posting_key, note, today())])

        site.change(request, change)
        return RedirectResponse("/applications", status_code=303)


def _add_employer_check(app: FastAPI, site: Site) -> None:
    today = site.config.today

    @app.post("/employers/check")
    def check_employer(request: Request, posting_key: Annotated[str, Form()]) -> RedirectResponse:
        researcher = site.config.researcher
        storage, _ = site.config.database.load(site.user(request))
        found = [e for e in views.open_postings(storage) if e.posting_key == posting_key]
        if researcher is None or not found:
            raise HTTPException(status_code=400, detail="invalid")
        entry = found[0]
        if employer_check.reusable(storage, entry.employer, today()) is None:
            if employer_check.limit_reached(storage, today()):
                raise HTTPException(status_code=429, detail="limit")
            try:
                check = researcher.check(entry.employer, entry.location, today())
            except ModelError:
                raise HTTPException(status_code=502, detail="model") from None
            site.change(request, lambda s: s.append_employer_checks([check]))
        return RedirectResponse("/", status_code=303)


def create_app(config: Config) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    site = Site(config, Jinja2Templates(directory=HERE / "templates"))
    site.templates.env.globals["demo"] = config.demo
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
    _add_basics(app, site)
    _add_pages(app, site)
    _add_actions(app, site)
    _add_employer_check(app, site)
    add_source_pages(app, site)
    add_profile_pages(app, site)
    add_cv_pages(app, site)
    add_alert_inbox(app, site)
    add_takeover_pages(app, site)
    return app
