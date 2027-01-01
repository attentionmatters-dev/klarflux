"""The page that takes over a downloaded Klarflux sheet (spec *Hosted app*, acceptance)."""

from typing import TYPE_CHECKING, Annotated

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse

from klarflux.hosted import takeover

if TYPE_CHECKING:
    from klarflux.hosted.web import Site

LABELS = {
    "postings": "Stellen",
    "verdicts": "Entscheidungen",
    "application_events": "Schritte bei Bewerbungen",
    "rules": "Regeln",
    "no_gos": "Grenzen",
    "sources": "Quellen",
}


def add_takeover_pages(app: FastAPI, site: "Site") -> None:
    waiting: dict[int, takeover.Workbook] = {}
    """The file a user uploaded and has not confirmed yet; gone after a restart."""

    def open_only(request: Request) -> int:
        if site.config.demo:
            raise HTTPException(status_code=404)
        return site.user(request)

    @app.get("/takeover", response_class=HTMLResponse)
    def show(request: Request) -> HTMLResponse:
        book = None if site.config.demo else waiting.get(site.user(request))
        return site.page(
            request,
            "takeover",
            held=takeover.held,
            counts=book.counts() if book else None,
            invalid=sum(book.invalid.values()) if book else 0,
            labels=LABELS,
        )

    @app.post("/takeover/upload")
    def upload(request: Request, file: Annotated[UploadFile, File()]) -> RedirectResponse:
        user = open_only(request)
        try:
            waiting[user] = takeover.read(file.file.read(takeover.MAX_FILE_BYTES + 1))
        except takeover.NotASheetError:
            raise HTTPException(status_code=400, detail="invalid") from None
        return RedirectResponse("/takeover", status_code=303)

    @app.post("/takeover/confirm")
    def confirm(request: Request) -> RedirectResponse:
        book = waiting.get(open_only(request))
        if book is None:
            raise HTTPException(status_code=400, detail="invalid")
        site.change(request, lambda storage: takeover.take_over(book, storage))
        del waiting[site.user(request)]
        return RedirectResponse("/", status_code=303)

    @app.post("/takeover/discard")
    def discard(request: Request) -> RedirectResponse:
        waiting.pop(open_only(request), None)
        return RedirectResponse("/takeover", status_code=303)
