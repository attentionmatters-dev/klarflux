"""The hosted application as it runs on the platform (ADR-0039).

Start it with ``uvicorn --factory klarflux.hosted.serve:app``. Everything comes
from the environment:

- ``KLARFLUX_DATABASE_URL``: the database of the application (ADR-0038).
- ``KLARFLUX_INVITED``: the addresses of the invited users, separated by commas.
  The list is applied at every start; who is no longer on it cannot get in.
- ``KLARFLUX_ANTHROPIC_API_KEY``: without it the pages offer no employer check and
  no upload of a CV.
- ``APP_COMMIT``: the commit the image was built from, answered at ``/version``.

The sign-in is the platform's (fruehlux ADR-0041): the application reads the
verified address from the request and decides who is invited.
"""

from __future__ import annotations

import os
from collections.abc import Mapping

from fastapi import FastAPI
from sqlalchemy import create_engine

from klarflux.ai import ModelError, model_from_env
from klarflux.hosted import cv, cv_split, employer_check
from klarflux.hosted.database import Database
from klarflux.hosted.web import Config, create_app
from klarflux.logging import log_event


def database(env: Mapping[str, str]) -> Database:
    """The database named in the environment, with its tables and its invited users."""
    url = env.get("KLARFLUX_DATABASE_URL", "")
    if not url:
        raise RuntimeError("KLARFLUX_DATABASE_URL is not set")
    db = Database(create_engine(url, pool_pre_ping=True))
    db.create_tables()
    db.set_invited(env.get("KLARFLUX_INVITED", "").split(","))
    return db


def config(env: Mapping[str, str]) -> Config:
    db = database(env)
    try:
        researcher: employer_check.Researcher | None = employer_check.WebResearcher.from_env()
    except ModelError:
        researcher = None
    try:
        splitter: cv.Splitter | None = cv_split.ModelSplitter(model_from_env())
    except ModelError:
        splitter = None
    log_event(
        "hosted.started",
        invited=len(db.invited_users()),
        employer_check=researcher is not None,
        cv_upload=splitter is not None,
        alerts=bool(env.get("KLARFLUX_ALERTS_TOKEN") and env.get("KLARFLUX_ALERTS_USER")),
    )
    return Config(
        db,
        version=env.get("APP_COMMIT", "unknown"),
        researcher=researcher,
        splitter=splitter,
        alerts_token=env.get("KLARFLUX_ALERTS_TOKEN") or None,
        alerts_user=env.get("KLARFLUX_ALERTS_USER") or None,
    )


def app() -> FastAPI:
    return create_app(config(os.environ))
