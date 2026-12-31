import json
import pathlib
import shutil
import subprocess
import sys

import pytest

SCRIPTS = pathlib.Path(__file__).resolve().parents[1] / "scripts"
SCRIPT = "test-score-build-music.py"
INTERPRETER = """
import json, os
from pathlib import Path

mode = Path("music.ly").read_text()
if mode == "crash":
    raise SystemExit(9)
if mode != "stale":
    Path("music.pdf").write_bytes(b"pdf")
if mode != "silent":
    event = dict(source="music.ly", log=".music.ly.log", returncode=int(mode=="fail"))
    Path(os.environ["BACA_LILYPOND_RESULTS"]).write_text(json.dumps(event))
"""


@pytest.fixture
def builds(tmp_path):
    for name in [SCRIPT, "_assembly.py", "_regression.py"]:
        shutil.copy(SCRIPTS / name, tmp_path)
    (tmp_path / "interpret-build-music.py").write_text(INTERPRETER)
    root = tmp_path / "example"
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    directory = root / "source" / "example" / "builds"
    for name in ["a-score", "b-score", "c-parts"]:
        build = directory / name
        build.mkdir(parents=True)
        (build / "music.ly").write_text("ok")
    (directory / "a-score/layout.ily").write_text("layout")
    (directory / "a-score/layout.py").write_text(
        'from pathlib import Path\nPath("layout.ily").write_text("layout")'
    )
    subprocess.run(["git", "add", "source"], cwd=root, check=True)
    return directory


def _run(builds, code):
    process = subprocess.run(
        [sys.executable, str(builds.parents[3] / SCRIPT), "--json", "report.json"],
        cwd=builds,
        capture_output=True,
        text=True,
    )
    assert process.returncode == code, process.stdout + process.stderr
    report = json.loads((builds / "report.json").read_text())
    assert report["schema"] == "baca.builds.v1"
    assert report["expected_builds"] == ["a-score", "b-score"]
    assert report["complete"] == (code != 2)
    assert report["exit_code"] == code
    first, second = report["builds"]
    assert second["status"] == "pass"
    assert len(second["steps"]) == 1
    return first


def test_layout_comparison(builds):
    first = _run(builds, 0)
    assert first["files"]["layout.ily"]["comparison"] == "same"
    script = builds / "a-score/layout.py"
    script.write_text(script.read_text().replace('"layout"', '"Layout"'))
    first = _run(builds, 1)
    assert "+Layout" in first["files"]["layout.ily"]["diff_preview"]
    assert len(first["steps"]) == 2


@pytest.mark.parametrize("mode", ["fail", "crash", "silent", "stale"])
def test_compilation_discrepancies(builds, mode):
    (builds / "a-score/music.ly").write_text(mode)
    (builds / "a-score/music.pdf").write_bytes(b"old")
    first = _run(builds, 2 if mode == "silent" else 1)
    step = first["steps"][-1]
    if mode == "fail":
        assert step["returncode"] == 0
        assert step["lilypond"][0]["returncode"] == 1
        assert first["files"]["music.pdf"]["state"] == "fresh"
    elif mode == "crash":
        assert step["returncode"] == 9
    elif mode == "silent":
        assert first["status"] == "error"
    else:
        assert first["files"]["music.pdf"]["state"] == "stale"


def test_missing_input(builds):
    (builds / "a-score/music.ly").unlink()
    first = _run(builds, 1)
    assert not first["steps"]
    assert first["issues"] == ["music.ly missing"]


def test_failed_layout(builds):
    (builds / "a-score/layout.py").write_text("raise SystemExit(7)")
    first = _run(builds, 1)
    assert len(first["steps"]) == 1
    assert first["steps"][0]["returncode"] == 7
    assert first["files"]["layout.ily"]["state"] == "stale"
