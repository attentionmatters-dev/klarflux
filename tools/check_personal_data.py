"""Fail if files contain terms from a personal-data denylist.

The denylist is never stored in the repository. It is read from the
environment variable ``KLARFLUX_DENYLIST`` (one term per line) or, if that is
not set, from the git-ignored file ``.denylist`` in the repository root.

Locally the check is skipped with a notice if no denylist is configured;
CI sets ``KLARFLUX_REQUIRE_DENYLIST`` so that a missing list fails the build.

Findings report file and line only, never the matched term (P8).

Every tracked file is read, whatever its name or encoding, and its name is
checked too. Files that are no text are searched byte by byte.

One line is exempt: the copyright line in ``LICENSE`` names the owner
(CLAUDE.md, hard rule 1).

Usage: ``python tools/check_personal_data.py [FILE ...]``
Without arguments, all files tracked by git are checked.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from collections.abc import Iterable
from pathlib import Path

ENV_VAR = "KLARFLUX_DENYLIST"
REQUIRE_VAR = "KLARFLUX_REQUIRE_DENYLIST"
LOCAL_FILE = Path(".denylist")
SKIPPED_FILES = {"uv.lock"}
LICENSE_FILE = Path("LICENSE")
COPYRIGHT_LINE = re.compile(r"^Copyright \(c\) \d{4} [^\W\d_]+(?: [^\W\d_]+){0,2}$", re.MULTILINE)
"""Year and a name of up to three words, nothing else: no address, number or further text."""
GAP = r"[\s#>*_.-]+"
"""Between the words of a term: spaces, a line break with comment signs, or signs in file names."""


def load_terms() -> list[str]:
    raw = os.environ.get(ENV_VAR)
    if raw is None and LOCAL_FILE.is_file():
        raw = LOCAL_FILE.read_text(encoding="utf-8")
    if not raw:
        return []
    return [line.strip() for line in raw.splitlines() if line.strip() and not line.startswith("#")]


def build_pattern(terms: Iterable[str]) -> re.Pattern[str]:
    """Terms as whole words, also in file names (``CV_Name_2026``) and over a line break."""
    alternatives = "|".join(_whole(term) for term in sorted(terms, key=len, reverse=True))
    return re.compile(alternatives, re.IGNORECASE)


def _whole(term: str) -> str:
    """No letter may touch a letter of the term, and no digit a digit."""
    first, last = (r"\d" if char.isdigit() else r"[^\W\d_]" for char in (term[0], term[-1]))
    words = GAP.join(re.escape(word) for word in term.split())
    return f"(?<!{first}){words}(?!{last})"


def find_matches(text: str, pattern: re.Pattern[str]) -> list[int]:
    """Return 1-based line numbers where a denylisted term starts."""
    text = "\n".join(text.splitlines())
    return sorted({text.count("\n", 0, m.start()) + 1 for m in pattern.finditer(text)})


def tracked_files() -> list[str]:
    """All tracked files; ``-z`` keeps names with umlauts or spaces as they are."""
    output = subprocess.run(["git", "ls-files", "-z"], check=True, capture_output=True).stdout
    return [os.fsdecode(name) for name in output.split(b"\0") if name]


def read_text(path: Path) -> str:
    """The content as text: UTF-16 with a byte order mark, UTF-8, else both readings of the bytes.

    A binary file may hold UTF-8 texts, for example the author of a PDF.
    """
    data = path.read_bytes()
    encodings = ["utf-16"] if data.startswith((b"\xff\xfe", b"\xfe\xff")) else []
    for encoding in [*encodings, "utf-8"]:
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1") + "\n" + data.decode("utf-8", errors="replace")


def searchable_text(path: Path) -> str:
    """The content without the one exempt line; the line numbers stay as they are."""
    text = read_text(path)
    return COPYRIGHT_LINE.sub("", text, count=1) if path == LICENSE_FILE else text


def main(argv: list[str]) -> int:
    terms = load_terms()
    if not terms:
        print(f"No denylist configured ({ENV_VAR} or {LOCAL_FILE}).")
        return 1 if os.environ.get(REQUIRE_VAR) else 0
    pattern = build_pattern(terms)
    files = argv[1:] or tracked_files()
    findings = checked = 0
    for number, name in enumerate(files, 1):
        path = Path(name)
        if path.name in SKIPPED_FILES or not path.is_file():
            continue
        checked += 1
        if find_matches(name, pattern):
            findings += 1
            print(f"File {number} of {len(files)}: denylisted term in the file name")
            continue
        for line in find_matches(searchable_text(path), pattern):
            findings += 1
            print(f"{name}:{line}: denylisted term")
    print(f"Checked {checked} file(s), {findings} finding(s).")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
