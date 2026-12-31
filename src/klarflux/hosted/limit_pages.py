"""The form for the user's limits (spec *Hosted app*, behaviour 3)."""

from typing import TYPE_CHECKING, Annotated

from fastapi import FastAPI, Form, Request
from fastapi.responses import RedirectResponse

from klarflux.hosted import limits
from klarflux.hosted.records import HostedStorage

if TYPE_CHECKING:
    from klarflux.hosted.web import Site


def add_limit_pages(app: FastAPI, site: "Site") -> None:
    today = site.config.today

    @app.post("/profile/limits")
    def set_limits(
        request: Request,
        home: Annotated[str, Form(max_length=120)] = "",
        salary: Annotated[str, Form(max_length=9)] = "",
        travel: Annotated[str, Form(max_length=3)] = "",
        drive_minutes: Annotated[str, Form(max_length=3)] = "",
    ) -> RedirectResponse:
        def change(storage: HostedStorage) -> None:
            wanted = limits.from_form(home, salary, travel, drive_minutes)
            limits.set_limits(storage, wanted, today())

        site.change(request, change)
        return RedirectResponse("/profile", status_code=303)
