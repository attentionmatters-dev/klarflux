"""The page of the search profile and its forms (spec *Hosted app*, behaviour 3 and 4)."""

from typing import TYPE_CHECKING, Annotated

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from klarflux.hosted import limits, profile, role_profile
from klarflux.hosted.limit_pages import add_limit_pages

if TYPE_CHECKING:
    from klarflux.hosted.web import Site


def add_profile_pages(app: FastAPI, site: "Site") -> None:
    today = site.config.today
    add_limit_pages(app, site)

    @app.get("/profile", response_class=HTMLResponse)
    def search_profile(request: Request) -> HTMLResponse:
        return site.page(
            request,
            "profile",
            profile=profile.search_profile,
            limits=limits.current,
            role_profile=role_profile.current,
            role_profile_saved=role_profile.saved_on,
        )

    @app.post("/profile/roles/decision")
    def decide(
        request: Request, name: Annotated[str, Form()], decision: Annotated[str, Form()]
    ) -> RedirectResponse:
        site.change(request, lambda s: profile.decide(s, name, decision, today()))
        return RedirectResponse("/profile", status_code=303)

    @app.post("/profile/roles/add")
    def add(request: Request, name: Annotated[str, Form()]) -> RedirectResponse:
        site.change(request, lambda s: profile.add(s, name, today()))
        return RedirectResponse("/profile", status_code=303)

    @app.post("/profile/role-profile")
    def save_role_profile(request: Request, text: Annotated[str, Form()] = "") -> RedirectResponse:
        site.change(request, lambda s: role_profile.save(s, text, today()))
        return RedirectResponse("/profile", status_code=303)
