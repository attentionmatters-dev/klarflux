import subprocess
from pathlib import Path

import pytest

from tools.check_personal_data import build_pattern, find_matches, main


def test_finds_term_case_insensitively() -> None:
    pattern = build_pattern(["Jane Example"])
    assert find_matches("first line\nwritten by jane example\n", pattern) == [2]


def test_ignores_term_inside_a_longer_word() -> None:
    pattern = build_pattern(["Example"])
    assert find_matches("see examples and counterexample", pattern) == []


def test_matches_multiple_terms() -> None:
    pattern = build_pattern(["Acme", "Jane"])
    assert find_matches("Acme\nnothing\nJane", pattern) == [1, 3]


@pytest.mark.parametrize(
    ("text", "lines"),
    [
        ("CV_Jane_Example_2026.pdf", [1]),
        ("CV_Example_2026.pdf", []),
        ("first\nby Jane\n# Example", [2]),
        ("call 0123-456 now", [1]),
        ("number 90123-4567", []),
    ],
)
def test_finds_terms_in_file_names_and_across_lines(text: str, lines: list[int]) -> None:
    assert find_matches(text, build_pattern(["Jane Example", "0123 456"])) == lines


def run_in(repository: Path, monkeypatch: pytest.MonkeyPatch, **files: bytes) -> int:
    monkeypatch.chdir(repository)
    monkeypatch.setenv("KLARFLUX_DENYLIST", "Jane Example\nBäispiel")
    subprocess.run(["git", "init", "-q"], check=True)
    for name, content in files.items():
        Path(name).write_bytes(content)
    subprocess.run(["git", "add", "-A"], check=True)
    return main(["check"])


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("notes.txt", b"Jane Example"),
        ("Übersicht mit Umlaut.txt", b"Jane Example"),
        ("latin.txt", "Frau Bäispiel".encode("latin-1")),
        ("wide.txt", "Jane Example".encode("utf-16")),
        ("binary.bin", b"\xff\x00\x81 Jane Example \x00"),
        ("author.pdf", b"\xff\x00 " + "Frau Bäispiel".encode()),
        ("Jane Example.txt", b"nothing"),
        ("CV_Jane_Example_1.txt", b"nothing"),
    ],
)
def test_every_tracked_file_is_checked(
    name: str,
    content: bytes,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert run_in(tmp_path, monkeypatch, **{name: content}) == 1
    assert "Jane" not in capsys.readouterr().out


def test_files_without_a_term_pass(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert run_in(tmp_path, monkeypatch, **{"clean.txt": b"nothing", "image.png": b"\x89PNG"}) == 0


def test_the_copyright_line_of_the_license_may_name_the_owner(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    content = b"MIT License\n\nCopyright (c) 2026 Jane Example\n\nPermission is granted"
    assert run_in(tmp_path, monkeypatch, LICENSE=content) == 0


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("LICENSE", b"MIT License\n\nWritten by Jane Example"),
        ("LICENSE", b"Copyright (c) 2026 Jane Example, 1 Example Road"),
        ("LICENSE", b"Copyright (c) 2026 Jane Example\nCopyright (c) 2026 Jane Example"),
        ("README.md", b"Copyright (c) 2026 Jane Example"),
    ],
)
def test_the_exemption_covers_nothing_else(
    name: str, content: bytes, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert run_in(tmp_path, monkeypatch, **{name: content}) == 1
