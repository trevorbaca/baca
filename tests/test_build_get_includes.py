"""Check include arguments at the Bača API and LilyPond process boundaries."""

import pathlib
import subprocess
from unittest.mock import Mock

import abjad
import pytest

import baca


def _install(monkeypatch, abjad_root, baca_root):
    for module, root in [(abjad, abjad_root), (baca, baca_root)]:
        monkeypatch.setattr(module, "__file__", str(root / "__init__.py"))
    return [f"--include={abjad_root / 'scm'}", f"--include={baca_root / 'scm'}"]


def test_get_includes(monkeypatch, tmp_path):
    expected = _install(
        monkeypatch, tmp_path / "Abjad Tools", tmp_path / "Bača's Tools"
    )
    assert baca.build.get_includes() == expected


@pytest.mark.parametrize(
    "abjad_directory, baca_directory",
    [
        ("abjad", "baca"),
        ("Mráz", "Bača"),
        ("Abjad Tools", "Baca Tools"),
        ("O'Brien", "baca"),
        ("O'Brien", "Composer's"),
        ("Abjad & Co", "Bača's Tools"),
    ],
    ids=["plain", "unicode", "spaces", "single-quote", "paired-quotes", "mixed"],
)
def test_run_lilypond_include_arguments(
    monkeypatch, tmp_path, abjad_directory, baca_directory
):
    root = pathlib.Path("/packages")
    expected = _install(monkeypatch, root / abjad_directory, root / baca_directory)
    monkeypatch.delenv("BACA_LILYPOND_RESULTS", raising=False)
    monkeypatch.delenv("BACA_RAW_LOG_DIRECTORY", raising=False)
    source = tmp_path / "music.ly"
    source.touch()
    run = Mock(return_value=subprocess.CompletedProcess([], 0, stdout=b"success\n"))
    monkeypatch.setattr(subprocess, "run", run)
    assert baca.build.run_lilypond(source) == 0
    run.assert_called_once()
    command = run.call_args.args[0]
    assert command[1 : command.index("-dno-point-and-click")] == expected
