"""Selection and form of the CV's experience lines (standard *Application documents*).

Part of the application checklist (``klarflux.application_check``).
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

# One CV line is one experience as context, output and outcome, not a story (standard, CV rule 4).
MAX_CV_LINE_WORDS = 35


@dataclass(frozen=True)
class Check:
    name: str
    passed: bool
    detail: str = ""


class CvLine(BaseModel):
    """One experience line of the CV with its parts, each quoted from the line."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    text: str = Field(min_length=1)
    ids: tuple[str, ...] = Field(min_length=1, description="Inventory IDs it rests on")
    requirement: str = Field(min_length=1, description="Name of the requirement it proves")
    relevance: Literal["direct", "transferable", "frame"] = Field(
        description="Seen from the hiring company; frame keeps a station visible without a proof"
    )
    context: str = Field(default="", description="Words of the line that give the situation")
    output: str = Field(default="", description="Words of the line that say what was done")
    outcome: str = Field(default="", description="Words of the line that say what changed")
    kept_without_outcome: str = Field(
        default="", description="The candidate's decision to keep the line without an outcome"
    )


class PassedOver(BaseModel):
    """An inventory entry that is not in the CV, with the reason."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(min_length=1)
    reason: str = Field(min_length=1)


def normalised(text: str) -> str:
    """Lower case, hyphens between letters dropped, whitespace collapsed.

    PDF text extraction splits hyphenated words ("low- code", "dis-\\ncovery");
    dropping the hyphen on both sides of a comparison makes them match.
    """
    return re.sub(r"\s+", " ", re.sub(r"(?<=\w)-\s*(?=\w)", "", text)).lower()


def line_faults(line: CvLine, cv_text: str) -> list[str]:
    """What keeps a CV line from being context, output and outcome in short form."""
    text = normalised(line.text)
    faults = []
    if text not in normalised(cv_text):
        faults.append("not in the CV")
    words = len(line.text.split())
    if words > MAX_CV_LINE_WORDS:
        faults.append(f"{words} words")
    parts = {"context": line.context, "output": line.output, "outcome": line.outcome}
    for name, part in parts.items():
        if not part.strip():
            if name != "outcome" or not line.kept_without_outcome.strip():
                faults.append(f"no {name}")
        elif normalised(part.strip()) not in text:
            faults.append(f"{name} not in the line")
    return faults


def check_selection(
    cv_lines: Sequence[CvLine],
    *,
    passed_over: Sequence[PassedOver],
    inventory_ids: Sequence[str],
    weights: Mapping[str, str],
    cv_text: str,
) -> list[Check]:
    """Selection per station and form of each CV line (standard, CV rules 2 to 4).

    Whether a line is the strongest proof is a judgement and stays with the review;
    this makes sure that the judgement was made for every entry and every line.
    ``weights`` maps each requirement of the posting to must, core or nice.
    """
    if not cv_lines:
        return [Check("cv-line-form", False, "no CV lines in the bundle")]
    faulty = [
        f"line {number} ({', '.join(faults)})"
        for number, line in enumerate(cv_lines, start=1)
        if (faults := line_faults(line, cv_text))
    ]
    kept = sum(1 for line in cv_lines if not line.outcome.strip())

    unknown = sorted(
        {
            line.requirement
            for line in cv_lines
            if line.relevance != "frame" and line.requirement not in weights
        }
    )
    proofs = sum(
        1
        for line in cv_lines
        if line.relevance != "frame" and weights.get(line.requirement) in ("must", "core")
    )
    total = len(cv_lines)

    used = {i for line in cv_lines for i in line.ids}
    invented = sorted(used - set(inventory_ids))
    unjudged = sorted(set(inventory_ids) - used - {p.id for p in passed_over})
    return [
        Check(
            "cv-line-form",
            not faulty,
            "; ".join(faulty) or f"{total} lines, {kept} kept without outcome",
        ),
        Check(
            "cv-line-relevance",
            not unknown and 3 * proofs >= 2 * total,
            f"unknown requirements: {', '.join(unknown)}"
            if unknown
            else f"{proofs} of {total} lines prove a must or core requirement",
        ),
        Check(
            "cv-line-source",
            not invented,
            f"IDs not in the inventory: {', '.join(invented)}" if invented else "",
        ),
        Check(
            "selection-complete",
            not unjudged,
            f"entries without a decision: {', '.join(unjudged)}" if unjudged else "",
        ),
    ]
