"""The page of the sources and its forms (spec *Hosted app*, behaviour 5)."""

from typing import TYPE_CHECKING, Annotated

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from klarflux.hosted import sources
from klarflux.models import SourceStatus, SourceType

if TYPE_CHECKING:
    from klarflux.hosted.web import Site

TYPE_LABELS = {
    SourceType.EMAIL_ALERT: "Job-Alert per E-Mail",
    SourceType.ATS_BOARD: "Stellenseite eines Arbeitgebers",
    SourceType.CAREER_PAGE: "Karriereseite",
    SourceType.PORTAL: "Stellenportal",
    SourceType.CAREER_SITEMAP: "Karriereseite",
}
STATUS_LABELS = {
    SourceStatus.ACTIVE: "An",
    SourceStatus.PAUSED: "Aus",
    SourceStatus.NOT_SUPPORTED: "Nicht lesbar",
}


def add_source_pages(app: FastAPI, site: "Site") -> None:
    today = site.config.today

    @app.get("/sources", response_class=HTMLResponse)
    def source_list(request: Request) -> HTMLResponse:
        return site.page(
            request, "sources", rows=sources.rows, types=TYPE_LABELS, statuses=STATUS_LABELS
        )

    @app.post("/sources/switch")
    def switch(
        request: Request, source_id: Annotated[str, Form()], to: Annotated[str, Form()]
    ) -> RedirectResponse:
        site.change(request, lambda s: sources.switch(s, source_id, to == "on", today()))
        return RedirectResponse("/sources", status_code=303)

    @app.post("/sources/add")
    def add(
        request: Request, name: Annotated[str, Form()], address: Annotated[str, Form()]
    ) -> RedirectResponse:
        site.change(request, lambda s: sources.add_board(s, name, address, today()))
        return RedirectResponse("/sources", status_code=303)
