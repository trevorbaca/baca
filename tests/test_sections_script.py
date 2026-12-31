import json
import os
import pathlib
import subprocess
import sys

import abjad
import pytest

import baca

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "scripts" / "test-sections.py"
BUILD = """from pathlib import Path
Path("music.ly").write_text("score")
Path("music.ily").write_text("music")
Path("music.pdf").write_bytes(b"pdf")
"""


@pytest.fixture
def score(tmp_path):
    root = tmp_path / "example"
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    sections = root / "source" / "example" / "sections"
    for number in ("01", "02"):
        section = sections / number
        section.mkdir(parents=True)
        (section / "music.py").write_text(BUILD)
        (section / "music.ly").write_text("score")
        (section / "music.ily").write_text("music")
    subprocess.run(["git", "add", "source"], cwd=root, check=True)
    return sections


def _run(score, *options, code=0):
    result = subprocess.run(
        [sys.executable, str(SCRIPT), *options, "--json", "report.json"],
        cwd=score,
        capture_output=True,
        text=True,
    )
    assert result.returncode == code, result.stdout + result.stderr
    report = json.loads((score / "report.json").read_text())
    assert report["exit_code"] == code
    return report


def test_nonzero_with_fresh_outputs_continues(score):
    (score / "01/music.py").write_text(BUILD + "raise SystemExit(7)\n")
    report = _run(score, code=1)
    assert report["complete"]
    assert report["summary"] == {"pass": 1, "fail": 1, "error": 0}
    first, second = report["sections"]
    assert first["returncode"] == 7
    assert first["files"]["music.pdf"] == dict(state="fresh", comparison="untracked")
    assert second["status"] == "pass"


def test_exact_diff_and_stale_files(score):
    first = score / "01"
    (first / "music.pdf").write_bytes(b"old")
    (first / "layout.ily").write_text("old")
    (first / "music.py").write_text(
        BUILD.split('Path("music.pdf")')[0].replace('"music"', '"Music"')
    )
    report = _run(score, code=1)
    files = report["sections"][0]["files"]
    assert files["music.ily"]["comparison"] == "changed"
    assert "+Music" in files["music.ily"]["diff_preview"]
    assert files["music.pdf"]["state"] == "stale"
    assert files["layout.ily"]["state"] == "stale"
    assert (first / "music.pdf").read_bytes() == b"old"


def test_missing_empty_and_stale_outputs(score):
    first = score / "01"
    (first / "music.py").write_text('open("music.ly", "w").close()')
    files = _run(score, code=1)["sections"][0]["files"]
    assert files["music.ly"]["state"] == "empty"
    assert files["music.ily"]["state"] == "stale"
    assert files["music.pdf"]["state"] == "missing"


def test_python_only_and_no_report(score):
    for path in score.glob("*/music.py"):
        path.write_text(BUILD.split('Path("music.pdf")')[0] + """
import sys
assert "--do-not-call-lilypond" in sys.argv
""")
    subprocess.run(
        [sys.executable, str(SCRIPT), "--do-not-call-lilypond"], cwd=score, check=True
    )
    assert not (score / "report.json").exists()
    report = _run(score, "--do-not-call-lilypond")
    for result in report["sections"]:
        assert "music.pdf" not in result["files"]


def test_lilypond_failure_with_successful_python(score):
    (score / "01/music.py").write_text(BUILD + """
import json, os
event = dict(source="music.ly", returncode=1, log=".music.ly.log")
Path(os.environ["BACA_LILYPOND_RESULTS"]).write_text(json.dumps(event))
""")
    report = _run(score, code=1)
    first = report["sections"][0]
    assert first["returncode"] == 0
    assert first["lilypond"][0]["returncode"] == 1
    assert first["status"] == "fail"


def test_lilypond_event(tmp_path, monkeypatch):
    def fake_run(path, *, flags, lilypond_log_file_path):
        lilypond_log_file_path.write_text("test\n")
        return 7

    monkeypatch.setattr(abjad.io, "run_lilypond", fake_run)
    monkeypatch.setattr(baca.build, "get_includes", lambda: "")
    source = tmp_path / "music.ly"
    source.touch()
    events = tmp_path / "events"
    monkeypatch.setenv("BACA_LILYPOND_RESULTS", str(events))
    assert baca.build.run_lilypond(source) == 7
    assert json.loads(events.read_text()) == dict(
        source=str(source), returncode=7, log=str(tmp_path / ".music.ly.log")
    )


def test_interrupted_report(score):
    if os.name != "posix":
        pytest.skip("Requires SIGINT")
    (score / "02/music.py").write_text("""
import os, signal
os.kill(os.getppid(), signal.SIGINT)
""")
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--json", "report.json"], cwd=score, timeout=15
    )
    assert result.returncode == 2
    report = json.loads((score / "report.json").read_text())
    assert not report["complete"]
    assert report["sections"][0]["status"] == "pass"
    assert report["expected_sections"] == ["01", "02"]


def test_no_sections_is_incomplete(score):
    for directory in score.iterdir():
        directory.rename(score / ("unused-" + directory.name))
    report = _run(score, code=2)
    assert not report["complete"]
    assert "No numbered sections" in report["error"]


def test_protect_unrelated_report(score):
    existing = score / "existing.json"
    existing.write_text("{}")
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--json", str(existing)],
        cwd=score,
        capture_output=True,
    )
    assert result.returncode == 2
    assert existing.read_text() == "{}"


@pytest.mark.parametrize("code", [0, 1])
def test_raw_regression_log(tmp_path, monkeypatch, code):
    import hashlib

    data = b"warning: crescendo too small\nexample\n   ^\nwarning: keep this\n"

    def fake_run(path, *, flags, lilypond_log_file_path):
        lilypond_log_file_path.write_bytes(data)
        return code

    monkeypatch.setattr(abjad.io, "run_lilypond", fake_run)
    monkeypatch.setattr(baca.build, "get_includes", lambda: "")
    source = tmp_path / "music.ly"
    source.touch()
    events = tmp_path / "events"
    archive = tmp_path / "raw"
    archive.mkdir()
    monkeypatch.setenv("BACA_RAW_LOG_DIRECTORY", str(archive))
    monkeypatch.delenv("BACA_LILYPOND_RESULTS", raising=False)
    assert baca.build.run_lilypond(source) == code
    assert not list(archive.iterdir())
    monkeypatch.setenv("BACA_LILYPOND_RESULTS", str(events))
    for _ in range(2):
        assert baca.build.run_lilypond(source) == code
    first, second = map(json.loads, events.read_text().splitlines())
    assert first["raw_log"] != second["raw_log"]
    for event in [first, second]:
        assert (archive / event["raw_log"]).read_bytes() == data
        assert event["raw_sha256"] == hashlib.sha256(data).hexdigest()
        assert pathlib.Path(event["log"]).read_bytes() == b"warning: keep this\n"


def test_no_stale_raw_log(tmp_path, monkeypatch):
    def timeout(*args, **kwargs):
        raise baca.build.TimeoutException("timeout")

    monkeypatch.setattr(abjad.io, "run_lilypond", timeout)
    monkeypatch.setattr(baca.build, "get_includes", lambda: "")
    source = tmp_path / "music.ly"
    source.touch()
    old = tmp_path / ".music.ly.log"
    old.write_text("old")
    events = tmp_path / "events"
    monkeypatch.setenv("BACA_RAW_LOG_DIRECTORY", str(tmp_path))
    monkeypatch.setenv("BACA_LILYPOND_RESULTS", str(events))
    with pytest.raises(RuntimeError, match="No fresh"):
        baca.build.run_lilypond(source)
    assert old.read_text() == "old"
    assert json.loads(events.read_text())["returncode"] == 124


STANDALONE = """import json
import os
import sys
from pathlib import Path

Path("music.ly").write_text("score")
if "--do-not-call-lilypond" not in sys.argv:
    Path("music.pdf").write_bytes(b"pdf")
    event = dict(source="music.ly", returncode=0, log=".music.ly.log")
    Path(os.environ["BACA_LILYPOND_RESULTS"]).write_text(json.dumps(event))
"""


@pytest.fixture
def standalone(score):
    root = score.parents[2]
    (root / "pyproject.toml").write_text(
        '[tool.score]\nbuilds = []\nstandalone-sections = ["02"]\n'
    )
    section = score / "02"
    subprocess.run(
        ["git", "rm", "-q", "--cached", "music.ily"], cwd=section, check=True
    )
    (section / "music.ily").unlink()
    (section / "music.py").write_text(STANDALONE)
    return section


def test_standalone_mixed_sections(score, standalone):
    report = _run(score)
    first, second = report["sections"]
    assert report["complete"]
    assert "music.ily" in first["files"]
    assert set(second["files"]) == {"music.ly", "music.pdf"}
    assert second["files"]["music.ly"]["comparison"] == "same"
    assert second["files"]["music.pdf"]["state"] == "fresh"
    assert second["lilypond"][0]["returncode"] == 0


def test_standalone_requires_declaration(score, standalone):
    (score.parents[2] / "pyproject.toml").unlink()
    second = _run(score, code=1)["sections"][1]
    assert second["issues"] == ["music.ily missing"]


def test_standalone_does_not_exempt_neighbor(score, standalone):
    (score / "01/music.ily").unlink()
    (score / "01/music.py").write_text(STANDALONE)
    first, second = _run(score, code=1)["sections"]
    assert first["issues"] == ["music.ily missing"]
    assert second["status"] == "pass"


def test_standalone_python_only(score, standalone):
    (score / "01/music.py").write_text(BUILD.split('Path("music.pdf")')[0])
    second = _run(score, "--do-not-call-lilypond")["sections"][1]
    assert set(second["files"]) == {"music.ly"}
    assert second["files"]["music.ly"]["state"] == "fresh"
    assert second["lilypond"] == []
    assert not (standalone / "music.pdf").exists()


@pytest.mark.parametrize(
    "original, replacement, issue",
    [
        ('write_text("score")', 'write_text("changed")', "music.ly changed"),
        ('Path("music.ly").write_text("score")', "pass", "music.ly stale"),
        ('Path("music.pdf").write_bytes(b"pdf")', "pass", "music.pdf stale"),
        ('write_bytes(b"pdf")', 'write_bytes(b"")', "music.pdf empty"),
    ],
)
def test_standalone_output_checks(score, standalone, original, replacement, issue):
    (standalone / "music.pdf").write_bytes(b"old")
    (standalone / "music.py").write_text(STANDALONE.replace(original, replacement))
    second = _run(score, code=1)["sections"][1]
    assert second["issues"] == [issue]


def test_standalone_layout_still_checked(score, standalone):
    (standalone / "layout.ily").write_text("old")
    second = _run(score, code=1)["sections"][1]
    assert second["issues"] == ["layout.ily stale"]


def test_standalone_compiler_failure(score, standalone):
    script = STANDALONE.replace("returncode=0", "returncode=7")
    (standalone / "music.py").write_text(script)
    second = _run(score, code=1)["sections"][1]
    assert second["returncode"] == 0
    assert len(second["issues"]) == 1
    assert "LilyPond exited 7" in second["issues"][0]


@pytest.mark.parametrize("source", [None, "other.ly"])
def test_standalone_requires_compiler_evidence(score, standalone, source):
    if source is None:
        script = STANDALONE.split("    event =")[0]
    else:
        script = STANDALONE.replace('source="music.ly"', f'source="{source}"')
    (standalone / "music.py").write_text(script)
    report = _run(score, code=2)
    assert not report["complete"]
    second = report["sections"][1]
    assert second["status"] == "error"
    assert "LilyPond" in " ".join(second["issues"])


@pytest.mark.parametrize(
    "value", ['"02"', "[2]", '["02", "02"]', '["03"]', '["../02"]']
)
def test_invalid_standalone_declaration(score, value):
    (score.parents[2] / "pyproject.toml").write_text(
        f"[tool.score]\nbuilds = []\nstandalone-sections = {value}\n"
    )
    report = _run(score, code=2)
    assert not report["complete"]
    assert "standalone" in report["error"]
    assert not list(score.glob("*/music.pdf"))
