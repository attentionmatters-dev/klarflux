"""Storage of the hosted application: every user's records in one database.

Each user works on a :class:`~klarflux.hosted.records.HostedStorage`, the
in-memory storage of the run with the lists of the application, that is loaded
from the database and saved back as a whole, so the rules of the storage
interface (P6) exist only once. A record is one row: user, kind (the name of the
list in the storage), position and the record as JSON. Every query names the
user, so no user can read another user's rows.

Two writers for the same user are told apart by a version number: the second
one to save fails and has to load again. The version also says when nothing
changed: the records read last are kept in memory for a few users and reused as
long as the version in the database is the same, so a page costs one small query
(#455). Records are immutable, so kept records can be shared; every caller gets
lists of its own. Saving writes only the rows added to a list, and the whole
list when it changed in another way.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from typing import Any, get_args, get_type_hints

from pydantic import BaseModel
from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    Date,
    Engine,
    ForeignKey,
    Integer,
    LargeBinary,
    MetaData,
    String,
    Table,
    delete,
    insert,
    select,
    update,
)

from klarflux.hosted.records import HostedStorage
from klarflux.storage import StorageError

KEPT_USERS = 8
"""For how many users the records read last stay in memory."""

metadata = MetaData()

users = Table(
    "app_user",
    metadata,
    Column("user_id", Integer, primary_key=True),
    Column("email", String(320), nullable=False, unique=True),
    Column("invited", Boolean, nullable=False, default=True),
    Column("version", Integer, nullable=False, default=0),
)

records = Table(
    "record",
    metadata,
    Column("user_id", ForeignKey("app_user.user_id", ondelete="CASCADE"), primary_key=True),
    Column("kind", String(40), primary_key=True),
    Column("position", Integer, primary_key=True),
    Column("payload", JSON, nullable=False),
)


alert_files = Table(
    "alert_file",
    metadata,
    Column("user_id", ForeignKey("app_user.user_id", ondelete="CASCADE"), primary_key=True),
    Column("message_id", String(200), primary_key=True),
    Column("received_on", Date, nullable=False),
    Column("body", LargeBinary, nullable=False),
)
"""Job alerts as the export delivered them, kept for a few days (``alert_inbox``)."""


class StaleStorageError(StorageError):
    """Someone else saved this user's records since they were loaded."""


def record_kinds() -> dict[str, type[BaseModel]]:
    """The lists of the storage and the model of their records."""
    hints = get_type_hints(HostedStorage)
    return {f.name: get_args(hints[f.name])[0] for f in dataclasses.fields(HostedStorage)}


Lists = dict[str, list[Any]]


def _lists(storage: HostedStorage) -> Lists:
    return {kind: list(getattr(storage, kind)) for kind in record_kinds()}


def _storage(lists: Lists) -> HostedStorage:
    storage = HostedStorage()
    for kind, rows in lists.items():
        getattr(storage, kind).extend(rows)
    return storage


def _rows(user_id: int, kind: str, records_: list[Any], start: int) -> list[dict[str, Any]]:
    return [
        {
            "user_id": user_id,
            "kind": kind,
            "position": start + i,
            "payload": record.model_dump(mode="json"),
        }
        for i, record in enumerate(records_)
    ]


@dataclasses.dataclass
class Database:
    """The users and their records."""

    engine: Engine
    _kept: dict[int, tuple[int, Lists]] = dataclasses.field(default_factory=dict, repr=False)

    def _keep(self, user_id: int, version: int, lists: Lists) -> None:
        self._kept.pop(user_id, None)
        self._kept[user_id] = (version, lists)
        while len(self._kept) > KEPT_USERS:
            self._kept.pop(next(iter(self._kept)))

    def create_tables(self) -> None:
        metadata.create_all(self.engine)

    def invite(self, email: str) -> int:
        """Add a user, or invite a known one again; returns the user's identifier."""
        address = email.strip().lower()
        with self.engine.begin() as connection:
            found = connection.execute(
                select(users.c.user_id).where(users.c.email == address)
            ).scalar()
            if found is None:
                created = connection.execute(
                    insert(users).values(email=address, invited=True, version=0)
                ).inserted_primary_key
                if created is None:
                    raise StorageError("user was not created")
                return int(created[0])
            connection.execute(update(users).where(users.c.user_id == found).values(invited=True))
            return int(found)

    def withdraw_invitation(self, email: str) -> None:
        """The user keeps their records but can no longer get in."""
        with self.engine.begin() as connection:
            connection.execute(
                update(users).where(users.c.email == email.strip().lower()).values(invited=False)
            )

    def invited_user(self, email: str) -> int | None:
        """The identifier of the invited user with this address, if there is one."""
        with self.engine.connect() as connection:
            found = connection.execute(
                select(users.c.user_id).where(
                    users.c.email == email.strip().lower(), users.c.invited.is_(True)
                )
            ).scalar()
        return None if found is None else int(found)

    def set_invited(self, emails: Iterable[str]) -> None:
        """Make exactly these addresses the invited users; nobody's records are deleted."""
        wanted = {email.strip().lower() for email in emails if email.strip()}
        with self.engine.connect() as connection:
            known = set(connection.execute(select(users.c.email).where(users.c.invited)).scalars())
        for address in sorted(known - wanted):
            self.withdraw_invitation(address)
        for address in sorted(wanted):
            self.invite(address)

    def invited_users(self) -> list[int]:
        """Every user with a valid invitation, oldest first."""
        with self.engine.connect() as connection:
            rows = connection.execute(
                select(users.c.user_id).where(users.c.invited).order_by(users.c.user_id)
            )
            return [int(user_id) for user_id in rows.scalars()]

    def delete_user(self, user_id: int) -> None:
        """Remove a user with all their records."""
        self._kept.pop(user_id, None)
        with self.engine.begin() as connection:
            connection.execute(delete(records).where(records.c.user_id == user_id))
            connection.execute(delete(alert_files).where(alert_files.c.user_id == user_id))
            connection.execute(delete(users).where(users.c.user_id == user_id))

    def load(self, user_id: int) -> tuple[HostedStorage, int]:
        """The user's storage and the version it was loaded at."""
        lists, version = self._read(user_id)
        return _storage(lists), version

    def _read(self, user_id: int) -> tuple[Lists, int]:
        kinds = record_kinds()
        with self.engine.connect() as connection:
            version = connection.execute(
                select(users.c.version).where(users.c.user_id == user_id)
            ).scalar()
            if version is None:
                self._kept.pop(user_id, None)
                raise StorageError("unknown user")
            kept = self._kept.get(user_id)
            if kept is not None and kept[0] == version:
                return kept[1], int(version)
            lists: Lists = {kind: [] for kind in kinds}
            rows = connection.execute(
                select(records.c.kind, records.c.payload)
                .where(records.c.user_id == user_id)
                .order_by(records.c.kind, records.c.position)
            )
            for kind, payload in rows:
                lists[kind].append(kinds[kind].model_validate(payload))
        self._keep(user_id, int(version), lists)
        return lists, int(version)

    def save(self, user_id: int, storage: HostedStorage, version: int) -> int:
        """Write the lists that changed since ``version``; returns the new version."""
        before, read_at = self._read(user_id)
        if read_at != version:
            raise StaleStorageError("records changed since they were loaded")
        after = _lists(storage)
        with self.engine.begin() as connection:
            claimed = connection.execute(
                update(users)
                .where(users.c.user_id == user_id, users.c.version == version)
                .values(version=version + 1)
            )
            if claimed.rowcount != 1:
                raise StaleStorageError("records changed since they were loaded")
            for kind, rows in after.items():
                old = before[kind]
                if rows == old:
                    continue
                kept = len(old) if rows[: len(old)] == old else 0
                if not kept:
                    connection.execute(
                        delete(records).where(records.c.user_id == user_id, records.c.kind == kind)
                    )
                if rows[kept:]:
                    connection.execute(insert(records), _rows(user_id, kind, rows[kept:], kept))
        self._keep(user_id, version + 1, after)
        return version + 1

    @contextmanager
    def session(self, user_id: int) -> Iterator[HostedStorage]:
        """Load the user's storage, hand it over and save it when the block ends well."""
        storage, version = self.load(user_id)
        yield storage
        self.save(user_id, storage, version)
