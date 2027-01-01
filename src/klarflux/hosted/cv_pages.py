"""The page of the CV and its forms (spec *Hosted app*, behaviour 2)."""

from collections import Counter
from datetime import date
from typing import TYPE_CHECKING, Annotated

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse

from klarflux.ai import ModelError
from klarflux.hosted import cv

if TYPE_CHECKING:
    from klarflux.hosted.web import Site


DAILY_UPLOADS = 5
"""Uploads per user and day; every upload is a paid model call."""


def add_cv_pages(app: FastAPI, site: "Site") -> None:
    today = site.config.today
    uploads: Counter[tuple[int, date]] = Counter()

    @app.get("/cv", response_class=HTMLResponse)
    def entries(request: Request) -> HTMLResponse:
        upload = site.config.splitter is not None and not site.config.demo
        return site.page(request, "cv", entries=cv.shown, upload=upload)

    @app.post("/cv/upload")
    def upload(request: Request, file: Annotated[UploadFile, File()]) -> RedirectResponse:
        splitter = site.config.splitter
        user = site.user(request)
        if splitter is None or site.config.demo:
            raise HTTPException(status_code=404)
        if uploads[user, today()] >= DAILY_UPLOADS:
            raise HTTPException(status_code=429, detail="daily limit")
        try:
            text = cv.pdf_text(file.file.read(cv.MAX_PDF_BYTES + 1))
        except ValueError:
            raise HTTPException(status_code=400, detail="invalid") from None
        uploads[user, today()] += 1
        try:
            drafts = splitter.split(text)
        except ModelError:
            raise HTTPException(status_code=400, detail="split failed") from None
        site.change(request, lambda s: cv.propose(s, drafts, today()))
        return RedirectResponse("/cv", status_code=303)

    @app.post("/cv/decision")
    def decide(
        request: Request, number: Annotated[int, Form()], decision: Annotated[str, Form()]
    ) -> RedirectResponse:
        site.change(request, lambda s: cv.decide(s, number, decision, today()))
        return RedirectResponse("/cv", status_code=303)

    @app.post("/cv/correct")
    def correct(
        request: Request,
        number: Annotated[int, Form()],
        station: Annotated[str, Form()],
        experience: Annotated[str, Form()],
        period: Annotated[str, Form()] = "",
    ) -> RedirectResponse:
        site.change(request, lambda s: cv.correct(s, number, station, period, experience, today()))
        return RedirectResponse("/cv", status_code=303)
