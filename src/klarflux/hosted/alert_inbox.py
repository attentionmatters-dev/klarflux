"""Job alerts delivered to the hosted application (spec *Hosted app*, behaviour 6).

The owner's alert export (ADR-0017) delivers each alert message once. The
application keeps the messages as delivered for a few days, like the buffer
folder of the export (ADR-0016), and every run reads all of them; postings read
twice are removed by the run. A message is checked against the format of the
export before it is kept. Logs counts only (P8).
"""

from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import delete, func, insert, select

from klarflux.alerts import AlertMessage
from klarflux.hosted.database import Database, alert_files
from klarflux.storage import StorageError

RETENTION_DAYS = 3
MAX_BYTES = 512_000
MAX_KEPT = 400


class InboxFullError(StorageError):
    """The user's inbox holds as many messages as it may."""


def accept(database: Database, user_id: int, raw: bytes, today: date) -> bool:
    """Keep one delivered message; ``False`` if it was delivered before.

    Raises ``pydantic.ValidationError`` for anything but a message of the export.
    """
    message = AlertMessage.model_validate_json(raw)
    mine = alert_files.c.user_id == user_id
    with database.engine.begin() as connection:
        connection.execute(
            delete(alert_files).where(
                mine, alert_files.c.received_on < today - timedelta(days=RETENTION_DAYS)
            )
        )
        known = connection.execute(
            select(alert_files.c.message_id).where(
                mine, alert_files.c.message_id == message.message_id
            )
        ).first()
        if known is not None:
            return False
        kept = connection.execute(select(func.count()).select_from(alert_files).where(mine))
        if int(kept.scalar() or 0) >= MAX_KEPT:
            raise InboxFullError("too many alert messages")
        connection.execute(
            insert(alert_files).values(
                user_id=user_id, message_id=message.message_id, received_on=today, body=raw
            )
        )
    return True


def files(database: Database, user_id: int) -> list[bytes]:
    """The user's delivered messages, oldest first, as a run reads them."""
    with database.engine.connect() as connection:
        rows = connection.execute(
            select(alert_files.c.body)
            .where(alert_files.c.user_id == user_id)
            .order_by(alert_files.c.received_on, alert_files.c.message_id)
        )
        return [bytes(body) for body in rows.scalars()]
