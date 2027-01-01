"""Where the owner's alert export delivers to (spec *Hosted app*, behaviour 6).

The one route a program calls. It knows no signed-in user: the caller shows a
token, and the messages go to the one user named in the configuration. Without
both the route does not exist. It takes in and gives nothing out.
"""

import hmac
from typing import TYPE_CHECKING

from fastapi import FastAPI, Request, Response
from pydantic import ValidationError

from klarflux.hosted import alert_inbox
from klarflux.logging import log_event

if TYPE_CHECKING:
    from klarflux.hosted.web import Site

PATH = "/inbound/alerts"
MIN_TOKEN = 32


async def _body(request: Request, limit: int) -> bytes | None:
    """The body of the request, or ``None`` once it is longer than ``limit``."""
    received = bytearray()
    async for chunk in request.stream():
        received.extend(chunk)
        if len(received) > limit:
            return None
    return bytes(received)


def _allowed(request: Request, token: str) -> bool:
    given = request.headers.get("authorization", "")
    return hmac.compare_digest(given.encode(), f"Bearer {token}".encode())


def add_alert_inbox(app: FastAPI, site: "Site") -> None:
    config = site.config

    @app.post(PATH)
    async def receive(request: Request) -> Response:
        token, address = config.alerts_token, config.alerts_user
        if not token or len(token) < MIN_TOKEN or not address:
            return Response(status_code=404)
        if not _allowed(request, token):
            return Response(status_code=401)
        user = config.database.invited_user(address)
        if user is None:
            return Response(status_code=404)
        raw = await _body(request, alert_inbox.MAX_BYTES)
        if raw is None:
            return Response(status_code=413)
        try:
            fresh = alert_inbox.accept(config.database, user, raw, config.today())
        except ValidationError:
            return Response(status_code=422)
        except alert_inbox.InboxFullError:
            return Response(status_code=507)
        log_event("hosted.alert.received", fresh=fresh)
        return Response(status_code=201 if fresh else 200)
