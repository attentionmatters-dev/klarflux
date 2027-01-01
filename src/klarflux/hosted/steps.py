"""The steps of a hosted run that judge a posting (spec *Hosted app*, behaviour 7).

The same steps as in every run (P6, P4). They differ in one thing only: the role
profile comes from the user's records, not from a document of a drive.
"""

from __future__ import annotations

import os
from datetime import date
from typing import cast

from klarflux.alert_texts import AlertTextStep
from klarflux.hosted import role_profile
from klarflux.hosted.records import HostedStorage
from klarflux.must_have_step import MustHaveStep
from klarflux.posting_texts import Reader
from klarflux.role_fit import Step
from klarflux.storage import Storage
from klarflux.work_model import WorkModelStep


def alert_text_step(storage: Storage, today: date) -> AlertTextStep:
    """Texts for alert postings from the employer's job board, judged like every posting."""
    from klarflux.ai import model_from_env
    from klarflux.alert_texts import run_step

    read = role_profile.reader(cast("HostedStorage", storage))
    return run_step(storage, today, role_profile.environment(os.environ), read, model_from_env)


def must_have_step(storage: Storage, today: date, texts: Reader) -> MustHaveStep:
    from klarflux.ai import model_from_env
    from klarflux.must_have_step import run_step

    return run_step(storage, today, role_profile.environment(os.environ), model_from_env, texts)


def role_fit_step(storage: Storage, today: date, texts: Reader) -> Step:
    from klarflux.ai import model_from_env
    from klarflux.role_fit import run_step

    read = role_profile.reader(cast("HostedStorage", storage))
    return run_step(
        storage, today, role_profile.environment(os.environ), read, model_from_env, texts
    )


def work_model_step(storage: Storage, today: date, texts: Reader) -> WorkModelStep:
    from klarflux.ai import model_from_env
    from klarflux.work_model import run_step

    read = role_profile.reader(cast("HostedStorage", storage))
    return run_step(
        storage, today, role_profile.environment(os.environ), read, model_from_env, texts
    )
