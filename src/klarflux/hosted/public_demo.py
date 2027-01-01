"""The open demo: the hosted application without a sign-in, on invented records.

Start it with ``uvicorn --factory klarflux.hosted.public_demo:app``. It needs no
database, no key and no invitation, and it calls no model (ADR-0011: synthetic
records only).

Everyone who only looks sees the same showcase. The first change gives a visitor
records of their own, found again through a cookie, so that no visitor sees what
another one typed. Nothing is kept: the records live in memory, a visitor's copy
ends after an hour, and the number of copies is limited.
"""

from __future__ import annotations

import os
import secrets
import time
from collections import OrderedDict
from collections.abc import Callable
from datetime import date
from http.cookies import SimpleCookie

from fastapi import FastAPI
from starlette.requests import Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from klarflux.hosted.database import Database
from klarflux.hosted.demo import DemoResearcher, fill, memory_database
from klarflux.hosted.web import AUTH_HEADER, Config, create_app, same_origin

COOKIE = "klarflux_demo"
SHOWCASE = "showcase@demo.invalid"
LIFETIME_SECONDS = 3600
MOST_VISITORS = 200


class Visitors:
    """Decides whose records a request sees, in place of the platform's sign-in."""

    def __init__(
        self,
        app: ASGIApp,
        database: Database,
        today: Callable[[], date] = date.today,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.app = app
        self.database = database
        self.today = today
        self.clock = clock
        self.since: OrderedDict[str, float] = OrderedDict()
        self._admit(SHOWCASE)

    def _admit(self, address: str) -> None:
        with self.database.session(self.database.invite(address)) as storage:
            fill(storage, self.today())

    def _leave(self, token: str) -> None:
        del self.since[token]
        user = self.database.invited_user(f"{token}@demo.invalid")
        if user is not None:
            self.database.delete_user(user)

    def _sweep(self) -> None:
        now = self.clock()
        for token, since in list(self.since.items()):
            if now - since >= LIFETIME_SECONDS or len(self.since) >= MOST_VISITORS:
                self._leave(token)

    def _new_visitor(self) -> str:
        self._sweep()
        token = secrets.token_urlsafe(16)
        self._admit(f"{token}@demo.invalid")
        self.since[token] = self.clock()
        return token

    def _known(self, request: Request) -> str | None:
        token = request.cookies.get(COOKIE)
        if token is None or token not in self.since:
            return None
        if self.clock() - self.since[token] >= LIFETIME_SECONDS:
            self._leave(token)
            return None
        return token

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request = Request(scope)
        token = self._known(request)
        new = token is None and request.method == "POST" and same_origin(request)
        if new:
            token = self._new_visitor()
        address = f"{token}@demo.invalid" if token else SHOWCASE
        name = AUTH_HEADER.lower().encode()
        headers = [(key, value) for key, value in scope["headers"] if key != name]
        headers.append((name, address.encode()))

        async def answer(message: Message) -> None:
            if new and message["type"] == "http.response.start":
                cookie: SimpleCookie = SimpleCookie()
                cookie[COOKIE] = token or ""
                cookie[COOKIE].update(
                    {"path": "/", "max-age": str(LIFETIME_SECONDS), "samesite": "Lax"}
                )
                cookie[COOKIE]["httponly"] = True
                cookie[COOKIE]["secure"] = True
                value = cookie.output(header="").strip().encode()
                message = {**message, "headers": [*message["headers"], (b"set-cookie", value)]}
            await send(message)

        await self.app({**scope, "headers": headers}, receive, answer)


def app() -> ASGIApp:
    database = memory_database()
    config = Config(
        database,
        version=os.environ.get("APP_COMMIT", "unknown"),
        researcher=DemoResearcher(),
        demo=True,
    )
    pages: FastAPI = create_app(config)
    return Visitors(pages, database)
