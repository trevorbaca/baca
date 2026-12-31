"""Exercise the public score runner with small, tracked publication inputs."""

import hashlib
import json
import pathlib
import subprocess
import sys

import pytest

RUNNER = (
    pathlib.Path(__file__).resolve().parents[1] / "scripts/test-score-build-music.py"
)


def _pdf(count):
    # A real page tree with blank pages, independent of TeX or font availability.
    kids = " ".join(f"{i + 3} 0 R" for i in range(count))
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Count {count} /Kids [{kids}] >>",
    ] + [
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 72 72] /Resources << >> >>"
    ] * count
    data = "%PDF-1.4\n"
    index = ["0000000000 65535 f \n"]
    for number, obj in enumerate(objects, 1):
        index.append(f"{len(data):010d} 00000 n \n")
        data += f"{number} 0 obj\n{obj}\nendobj\n"
    offset = len(data)
    data += f"xref\n0 {len(index)}\n" + "".join(index)
    data += (
        f"trailer\n<< /Root 1 0 R /Size {len(index)} >>\nstartxref\n{offset}\n%%EOF\n"
    )
    return data.encode("ascii")


def _git(root, *args):
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)


@pytest.fixture
def publication(tmp_path, request):
    root = tmp_path / "piece"
    build = root / "source/piece/builds/ledger-score"
    build.mkdir(parents=True)
    assets = build.parent / "assets"
    assets.mkdir()
    (build / "front-cover.tex").write_text("front")
    (build / "back-cover.tex").write_text("back")
    if getattr(request, "param", "archipel") == "cary":
        pages = {
            "../assets/preface.pdf": 4,
            "music-page-1.pdf": 1,
            "music-pages-2--.pdf": 8,
        }
        middle = list(pages)
        (build / "music-page-1-untitled.pdf").write_bytes(_pdf(1))
    else:
        pages = {"music.pdf": 17}
        middle = ["preface.tex", "music.pdf"]
        (build / "preface.tex").write_text(r"\input{../assets/body.tex}")
        (assets / "body.tex").write_text("preface")
        (build / "_music.ly").write_text("archival source")
    inputs = ["front-cover.tex", *middle, "back-cover.tex"]
    for path, count in pages.items():
        (build / path).write_bytes(_pdf(count))
    lines = [r"% \includepdf[pages=-]{unused.pdf}"]
    for path in inputs:
        pdf = pathlib.Path(path).with_suffix(".pdf").as_posix()
        lines.append(r"\includepdf[pages=-]{" + pdf + "}")
    (build / "score.tex").write_text("\n".join(lines) + "\n")
    counts = ", ".join(f'"{k}" = {v}' for k, v in pages.items())
    (root / "pyproject.toml").write_text(
        '[tool.score]\nbuilds = []\nassembled-builds = ["ledger-score"]\n'
        "[tool.score.assemblies.ledger-score]\n"
        f"inputs = {json.dumps(inputs)}\npages = {{ {counts} }}\n"
    )
    _git(root, "init", "-q")
    _git(root, "add", "-f", ".")
    return root, build, inputs, pages


def _run(root, *options):
    report = root.parent / "results.json"
    result = subprocess.run(
        [sys.executable, str(RUNNER), *options, "--json", str(report)],
        cwd=root / "source/piece/builds",
        capture_output=True,
        text=True,
    )
    assert report.exists(), result.stderr
    data = json.loads(report.read_text())
    assert data["schema"] == "baca.builds.v1"
    assert data["exit_code"] == result.returncode
    assert data["complete"] == (result.returncode != 2)
    return data


@pytest.mark.parametrize("publication", ["archipel", "cary"], indirect=True)
def test_assembled_publication(publication):
    root, build, inputs, pages = publication
    data = _run(root)
    assert data["exit_code"] == 0, data
    assert data["expected_builds"] == ["ledger-score"]
    (item,) = data["builds"]
    assert item["status"] == "pass" and item["mode"] == "assembled"
    assert not item["steps"] and not item["files"]
    paths = {"score.tex", *inputs}
    if "preface.tex" in paths:
        paths.add("../assets/body.tex")
    assert {r["path"] for r in item["resources"]} == paths
    for r in item["resources"]:
        path = r["path"]
        assert r["sha256"] == hashlib.sha256((build / path).read_bytes()).hexdigest()
        assert r.get("pages") == pages.get(path)
    _git(root, "diff", "--exit-code")


@pytest.mark.parametrize(
    "case,clue",
    [
        ("missing", "music.pdf"),
        ("empty", "music.pdf"),
        ("corrupt", "music.pdf"),
        ("pages", "page"),
        ("untracked", "untracked"),
        ("changed", "git"),
        ("nested", "body.tex"),
        ("manifest", "score.tex"),
        ("order", "score.tex"),
        ("selection", "score.tex"),
        ("escape", "unsafe"),
    ],
)
def test_damaged_assembly(publication, case, clue):
    root, build, _, _ = publication
    pdf = build / "music.pdf"
    tex = build / "score.tex"
    if case == "missing":
        pdf.unlink()
    elif case == "empty":
        pdf.write_bytes(b"")
    elif case == "corrupt":
        pdf.write_bytes(b"%PDF-damaged")
    elif case == "pages":
        pdf.write_bytes(_pdf(16))
    elif case == "untracked":
        _git(build, "rm", "--cached", "music.pdf")
    elif case == "changed":
        (build / "front-cover.tex").write_text("changed")
    elif case == "nested":
        (build.parent / "assets/body.tex").unlink()
    elif case == "manifest":
        tex.unlink()
    elif case == "escape":
        (build / "preface.tex").write_text(r"\input{../../outside.tex}")
    elif case == "order":
        lines = tex.read_text().splitlines()
        lines[1], lines[2] = lines[2], lines[1]
        tex.write_text("\n".join(lines))
    elif case == "selection":
        tex.write_text(tex.read_text().replace("pages=-", "pages=1"))
    # Exercise content validation even when the damaged file is staged.
    if case in ("corrupt", "pages", "order", "selection", "escape"):
        _git(root, "add", "-f", "source")
    data = _run(root)
    assert data["exit_code"] == 1
    (item,) = data["builds"]
    assert item["status"] == "fail"
    assert clue in " ".join(item["issues"]).lower(), item["issues"]


@pytest.mark.parametrize(
    "case",
    [
        "overlap",
        "duplicate",
        "unknown",
        "missing",
        "extra",
        "no-spec",
        "no-count",
        "zero",
        "boolean",
    ],
)
def test_invalid_inventory(publication, case):
    root, build, _, _ = publication
    f = root / "pyproject.toml"
    text = f.read_text()
    if case == "overlap":
        text = text.replace("builds = []", 'builds = ["ledger-score"]')
    elif case == "duplicate":
        text = text.replace('["ledger-score"]', '["ledger-score", "ledger-score"]')
    elif case == "unknown":
        text = text.replace("ledger-score", "unknown-score")
    elif case == "missing":
        build.rename(build.parent / "archive")
    elif case == "extra":
        (build.parent / "extra-score").mkdir()
    elif case == "no-spec":
        text = text.split("[tool.score.assemblies")[0]
    elif case == "no-count":
        text = text.split("pages =")[0] + "pages = {}\n"
    elif case == "zero":
        text = text.replace("= 17", "= 0")
    elif case == "boolean":
        text = text.replace("= 17", "= true")
    f.write_text(text)
    data = _run(root)
    assert data["exit_code"] == 2, data


def test_mixed_publication_still_requires_engraved_source(publication):
    root, build, _, _ = publication
    f = root / "pyproject.toml"
    f.write_text(f.read_text().replace("builds = []", 'builds = ["tabloid-score"]'))
    (build.parent / "tabloid-score").mkdir()
    data = _run(root)
    assert data["exit_code"] == 1
    assembly, engraving = data["builds"]
    assert assembly["status"] == "pass" and not assembly["steps"]
    assert engraving["issues"] == ["music.ly missing"]


def test_unrenderable_pdf(publication):
    root, build, _, _ = publication
    # Keep the page tree readable but reference a malformed content stream.
    pdf = build / "music.pdf"
    original = pdf.read_bytes()
    damaged = original.replace(b"/Resources << >>", b"/Contents 99 0 R", 1)
    assert len(damaged) == len(original) and damaged != original
    pdf.write_bytes(damaged)
    _git(root, "add", "-f", "source")
    data = _run(root)
    assert data["exit_code"] == 1
    (item,) = data["builds"]
    assert "music.pdf" in " ".join(item["issues"])


@pytest.fixture
def generated(publication):
    root, build, _, _ = publication
    sections = build.parent.parent / "sections"
    inputs = ["front-cover.tex", "preface.tex"]
    pages = {}
    for number, count in [("01", 5), ("02", 14)]:
        section = sections / number
        section.mkdir(parents=True)
        pdf = f"../../sections/{number}/music.pdf"
        inputs.append(pdf)
        pages[pdf] = count
        (section / "music.ly").write_text("score")
        script = """import json, os
from pathlib import Path
Path("music.ly").write_text("score")
event = dict(source="music.ly", returncode=0, log=".music.ly.log")
Path(os.environ["BACA_LILYPOND_RESULTS"]).write_text(json.dumps(event))
"""
        if number == "01":
            (section / "music.ily").write_text("music")
            script += 'Path("music.ily").write_text("music")\n'
        script += f'Path("music.pdf").write_bytes({_pdf(count)!r})\n'
        (section / "music.py").write_text(script)
    inputs.append("back-cover.tex")
    (build / "music.pdf").unlink()
    (build / "score.tex").write_text(
        "".join(
            r"\includepdf[pages=-]{"
            + str(pathlib.Path(name).with_suffix(".pdf"))
            + "}\n"
            for name in inputs
        )
    )
    counts = ", ".join(f'"{k}" = {v}' for k, v in pages.items())
    (root / "pyproject.toml").write_text(
        '[tool.score]\nbuilds = []\nstandalone-sections = ["02"]\n'
        'assembled-builds = ["ledger-score"]\n'
        '[tool.score.assemblies.ledger-score]\ngenerated-sections = ["01", "02"]\n'
        f"inputs = {json.dumps(inputs)}\npages = {{ {counts} }}\n"
    )
    _git(root, "add", "-A", "-f", ".")
    report = root.parent / "sections.json"
    subprocess.run(
        [
            sys.executable,
            str(RUNNER.with_name("test-sections.py")),
            "--json",
            str(report),
        ],
        cwd=root,
        check=True,
    )
    return root, build, report, pages


def test_section_pdf_evidence(generated):
    root, build, report, pages = generated
    data = json.loads(report.read_text())
    for item, name in zip(data["sections"], pages, strict=True):
        digest = hashlib.sha256((build / name).read_bytes()).hexdigest()
        assert item["files"]["music.pdf"]["sha256"] == digest
        assert item["files"]["music.pdf"]["comparison"] == "untracked"


def test_generated_assembly(generated):
    root, build, report, pages = generated
    before = {name: (build / name).stat().st_mtime_ns for name in pages}
    data = _run(root, "--sections-report", str(report))
    assert data["exit_code"] == 0
    (item,) = data["builds"]
    assert item["mode"] == "assembled" and not item["steps"]
    resources = {r["path"]: r for r in item["resources"]}
    assert set(resources) == {
        "score.tex",
        "preface.tex",
        "../assets/body.tex",
        "front-cover.tex",
        "back-cover.tex",
        *pages,
    }
    for name, count in pages.items():
        pdf = build / name
        assert resources[name]["pages"] == count
        assert resources[name]["sha256"] == hashlib.sha256(pdf.read_bytes()).hexdigest()
        assert pdf.stat().st_mtime_ns == before[name]


def test_generated_assembly_requires_report(generated):
    root, _, _, _ = generated
    assert _run(root)["exit_code"] == 2


@pytest.mark.parametrize(
    "case",
    [
        "schema",
        "score",
        "root",
        "python_only",
        "incomplete",
        "failed",
        "missing",
        "duplicate",
        "inventory",
        "stale",
        "digest",
        "compiler",
        "source",
    ],
)
def test_invalid_section_evidence(generated, case):
    root, build, report, pages = generated
    data = json.loads(report.read_text())
    first, second = data["sections"]
    # Isolate the consumer checks even before the producer supplies digests.
    for item, name in zip(data["sections"], pages, strict=True):
        item["files"]["music.pdf"]["sha256"] = hashlib.sha256(
            (build / name).read_bytes()
        ).hexdigest()
    if case in ("schema", "score", "root"):
        data[case] = "unrelated"
    elif case == "python_only":
        data["python_only"] = True
    elif case == "incomplete":
        data["complete"] = False
    elif case == "failed":
        second["status"] = "fail"
        data["exit_code"] = 1
    elif case == "missing":
        data["sections"].pop()
    elif case == "duplicate":
        data["sections"].append(first)
    elif case == "inventory":
        data["expected_sections"].reverse()
    elif case == "stale":
        second["files"]["music.pdf"]["state"] = "stale"
    elif case == "digest":
        del second["files"]["music.pdf"]["sha256"]
    elif case == "compiler":
        second["lilypond"] = []
    elif case == "source":
        second["lilypond"][0]["source"] = "other.ly"
    report.write_text(json.dumps(data))
    assert _run(root, "--sections-report", str(report))["exit_code"] == 2


@pytest.mark.parametrize(
    "case, clue",
    [
        ("changed", "music.pdf"),
        ("missing", "music.pdf"),
        ("count", "page"),
        ("order", "order"),
        ("escape", "music.pdf"),
        ("tracked", "index"),
        ("damaged", "music.pdf"),
    ],
)
def test_generated_resource_checks(generated, case, clue):
    root, build, report, pages = generated
    name = list(pages)[1]
    pdf = build / name
    if case == "changed":
        pdf.write_bytes(pdf.read_bytes() + b"% changed\n")
    elif case == "missing":
        pdf.unlink()
    elif case == "count":
        config = root / "pyproject.toml"
        config.write_text(config.read_text().replace("= 14", "= 15"))
    elif case == "order":
        tex = build / "score.tex"
        lines = tex.read_text().splitlines()
        lines[2], lines[3] = lines[3], lines[2]
        tex.write_text("\n".join(lines))
        _git(root, "add", str(tex))
    elif case == "escape":
        outside = root.parent / "outside.pdf"
        pdf.rename(outside)
        pdf.symlink_to(outside)
    elif case == "tracked":
        (build.parent / "assets/body.tex").write_text("changed")
    elif case == "damaged":
        damaged = pdf.read_bytes().replace(b"/Resources << >>", b"/Contents 99 0 R", 1)
        pdf.write_bytes(damaged)
        data = json.loads(report.read_text())
        data["sections"][1]["files"]["music.pdf"]["sha256"] = hashlib.sha256(
            damaged
        ).hexdigest()
        report.write_text(json.dumps(data))
    data = _run(root, "--sections-report", str(report))
    assert data["exit_code"] == 1
    assert clue in " ".join(data["builds"][0]["issues"]).lower()


@pytest.mark.parametrize(
    "names", [["01"], ["01", "01"], ["02", "01"], ["01", "../02"], "02"]
)
def test_generated_inventory(generated, names):
    root, _, report, _ = generated
    config = root / "pyproject.toml"
    config.write_text(config.read_text().replace('["01", "02"]', json.dumps(names)))
    assert _run(root, "--sections-report", str(report))["exit_code"] == 2
