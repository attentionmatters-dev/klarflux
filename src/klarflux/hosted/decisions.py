"""The record of the user's decisions, kept for learning (spec *Hosted app*, behaviour 15).

A verdict says what counts now. This record says what happened: every
decision in order, with the reason and with what the system had said about
the posting at that moment. Nothing reads it yet; it exists so that a later
version can learn from it.
"""

from __future__ import annotations

import hashlib
from datetime import date

from klarflux import role_fit
from klarflux.hosted.records import DecisionRecord, DismissReason, HostedStorage, Shown
from klarflux.inbox_records import VERDICTS

REASONS: dict[DismissReason, str] = {
    DismissReason.ROLE: "Aufgabe passt nicht",
    DismissReason.LEVEL: "Ebene passt nicht",
    DismissReason.PLACE: "Ort oder Arbeitsmodell",
    DismissReason.EMPLOYER: "Arbeitgeber",
    DismissReason.TERMS: "Gehalt oder Bedingungen",
    DismissReason.OTHER: "Anderer Grund",
}


def rules_digest(storage: HostedStorage) -> str:
    """A short name for the state of the rules and no-gos a decision was taken under."""
    parts = sorted(
        [
            *(f"rule:{r.rule_id}:{r.statement}" for r in storage.active_rules()),
            *(f"no-go:{n.model_dump_json()}" for n in storage.active_no_gos()),
        ]
    )
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()[:12]


def _assessment(storage: HostedStorage, posting_key: str) -> dict[str, object]:
    """What the list said about the posting: where it stood and how it was judged."""
    decided = posting_key in VERDICTS.counting(storage.verdicts())
    said: dict[str, object] = {"shown": Shown.DECIDED}
    ranked = sorted(storage.shortlist, key=lambda i: i.rank)
    for item in ranked:
        if item.posting_key == posting_key:
            said.update(rank=item.rank, listed=len(ranked), fit=item.fit, said=item.reason)
            said["shown"] = Shown.DECIDED if decided else Shown.LIST
    if any(t.posting_key == posting_key for t in storage.triage_items()) and not decided:
        said["shown"] = Shown.TITLE_ONLY
    for sorted_out in storage.sorted_out:
        if sorted_out.posting_key == posting_key:
            said.update(said=sorted_out.reason, exclusion=sorted_out.exclusion)
            said["shown"] = Shown.DECIDED if decided else Shown.SORTED_OUT
    fits = [f for f in storage.all_role_fits() if f.posting_key == posting_key]
    if fits:
        last = fits[-1]
        said.update(model=last.model, profile_version=last.profile_version, wildcard=last.wildcard)
        said.setdefault("fit", last.fit)
        said.setdefault("said", last.reason)
    return said


def record_for(
    storage: HostedStorage,
    posting_key: str,
    choice: str,
    reason_code: str,
    text: str | None,
    today: date,
) -> DecisionRecord:
    """The record of one decision; call it before the verdict is appended."""
    dismissed = choice == "dismiss"
    return DecisionRecord.model_validate(
        {
            **_assessment(storage, posting_key),
            "posting_key": posting_key,
            "decided_on": today,
            "choice": choice,
            "reason_code": DismissReason(reason_code) if dismissed and reason_code else None,
            "reason": (text or "").strip() or None,
            "prompt_version": role_fit.PROMPT_VERSION,
            "rules": rules_digest(storage),
        }
    )


def history(storage: HostedStorage, posting_key: str) -> list[DecisionRecord]:
    """Every decision on a posting, the first one first."""
    return [d for d in storage.decisions if d.posting_key == posting_key]


def reason_labels(storage: HostedStorage) -> dict[str, str]:
    """The picked reason of the latest decision per posting, in the user's words."""
    return {
        d.posting_key: REASONS[d.reason_code] if d.reason_code else "" for d in storage.decisions
    }
