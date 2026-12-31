"""Verify tracked publication inputs and freshly generated section PDFs without running TeX or LilyPond."""

import hashlib
import json
import os
import re
import subprocess
import tomllib
from pathlib import Path

from _regression import git


def _strings(value):
    return isinstance(value, list) and all(isinstance(x, str) and x for x in value)


def _section_digests(root, report):
    if report is None:
        raise ValueError("Generated assemblies require --sections-report")
    data = json.loads(report.read_text())
    directory = root / "source" / root.name / "sections"
    names = sorted(
        p.name for p in directory.iterdir() if p.is_dir() and p.name[0].isdigit()
    )
    if (
        not isinstance(data, dict)
        or data.get("schema") != "baca.sections.v1"
        or data.get("root") != str(root)
        or data.get("score") != root.name
        or data.get("complete") is not True
        or data.get("python_only") is not False
        or data.get("exit_code") != 0
        or data.get("expected_sections") != names
        or not isinstance(data.get("sections"), list)
        or len(data["sections"]) != len(names)
    ):
        raise ValueError(f"Invalid or incomplete section report for {root}")
    digests = {}
    for name, item in zip(names, data["sections"], strict=True):
        section = directory / name
        try:
            pdf = item["files"]["music.pdf"]
            calls = item["lilypond"]
            valid = (
                item["section"] == name
                and item["directory"] == str(section)
                and item["status"] == "pass"
                and item["issues"] == []
                and item["returncode"] == 0
                and pdf["state"] == "fresh"
                and pdf["comparison"] == "untracked"
                and re.fullmatch("[a-f0-9]{64}", pdf["sha256"])
                and isinstance(calls, list)
                and all(call["returncode"] == 0 for call in calls)
                and any(
                    section / call["source"] == section / "music.ly" for call in calls
                )
            )
        except TypeError, KeyError:
            valid = False
        if not valid:
            raise ValueError(f"Invalid section evidence for {name}")
        digests[name] = pdf["sha256"]
    return digests


def inventory(root, builds, sections_report=None):
    path = root / "pyproject.toml"
    if not path.exists():
        return {}
    score = tomllib.loads(path.read_text()).get("tool", {}).get("score")
    if score is None:
        return {}
    if not isinstance(score, dict):
        raise ValueError("Invalid tool.score table")
    engraved = score.get("builds")
    assembled = score.get("assembled-builds", [])
    specs = score.get("assemblies", {})
    if (
        not _strings(engraved)
        or not _strings(assembled)
        or not isinstance(specs, dict)
        or sorted(engraved + assembled) != [p.name for p in builds]
        or sorted(assembled) != sorted(specs)
    ):
        raise ValueError("build inventory mismatch in pyproject.toml")
    digests = None
    for name, spec in specs.items():
        if not isinstance(spec, dict) or not _strings(spec.get("inputs")):
            raise ValueError(f"Invalid assembly inputs for {name}")
        inputs = spec["inputs"]
        pages = spec.get("pages")
        if (
            not isinstance(pages, dict)
            or not pages
            or set(pages) != {x for x in inputs if x.endswith(".pdf")}
            or not all(type(n) is int and n > 0 for n in pages.values())
        ):
            raise ValueError(f"Invalid page inventory for {name}")
        numbers = spec.get("generated-sections", [])
        if not _strings(numbers) or len(set(numbers)) != len(numbers):
            raise ValueError(f"Invalid generated sections for {name}")
        paths = [f"../../sections/{number}/music.pdf" for number in numbers]
        if paths != [x for x in inputs if x.startswith("../../sections/")]:
            raise ValueError(f"Generated section inventory mismatch for {name}")
        spec["generated"] = {}
        if numbers:
            if digests is None:
                digests = _section_digests(root, sections_report)
            for number, path in zip(numbers, paths, strict=True):
                if number not in digests:
                    raise ValueError(f"Unknown generated section {number}")
                spec["generated"][path] = digests[number]
    return specs


def _verify_pdf(path, expected):
    info = subprocess.run(
        ["pdfinfo", path], env=dict(os.environ, LC_ALL="C"), capture_output=True
    )
    count = re.search(rb"^Pages:\s+(\d+)", info.stdout, re.M)
    if info.returncode or not count:
        raise ValueError(f"invalid PDF {path}")
    if int(count[1]) != expected:
        raise ValueError(
            f"wrong page count for {path}, expected {expected}, found {int(count[1])}"
        )
    # Poppler can report damaged page streams even when it exits successfully.
    render = subprocess.run(
        ["pdftoppm", "-gray", "-r", "36", path],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        env=dict(os.environ, LC_ALL="C"),
    )
    if render.returncode or b"Error" in render.stderr:
        raise ValueError(f"PDF render failed for {path}")


def check(root, build, spec, result):
    result.update(mode="assembled", resources=[])
    seen = set()

    def resource(name):
        path = (build / name).resolve()
        digest = spec["generated"].get(name)
        if digest is not None:
            if path != Path(os.path.abspath(build / name)):
                raise ValueError(f"unsafe generated input {name}")
        elif (
            Path(name).is_absolute()
            or not path.is_relative_to(build.parent)
            or path.suffix not in (".tex", ".pdf")
        ):
            raise ValueError(f"unsafe or unsupported input {name}")
        if path in seen:
            return ""
        seen.add(path)
        if not path.is_file() or not path.stat().st_size:
            raise ValueError(f"missing or empty {name}")
        relative = str(path.relative_to(root))
        tracked = git(root, "--literal-pathspecs", "ls-files", "--", relative)
        data = path.read_bytes()
        item = dict(path=name, sha256=hashlib.sha256(data).hexdigest())
        if digest is not None:
            if tracked or digest != item["sha256"]:
                raise ValueError(f"{name} tracked or changed since section regression")
        elif not tracked:
            raise ValueError(f"untracked {name}")
        elif data != git(root, "show", ":" + relative):
            result["issues"].append(f"{name} differs from Git index")
        result["resources"].append(item)
        if path.suffix == ".pdf":
            pages = spec["pages"].get(name)
            if pages is None:
                raise ValueError(f"undeclared PDF {name}")
            _verify_pdf(path, pages)
            item["pages"] = pages
            return ""
        # Only literal braced inputs in the score templates are supported.
        text = "\n".join(line.split("%")[0] for line in data.decode().splitlines())
        for child in re.findall(r"\\input\s*\{([^}]+)\}", text):
            resource(child)
        return text

    try:
        text = resource("score.tex")
        refs = re.findall(r"\\includepdf\[pages=-\]\{([^}]+)\}", text)
        expected = [str(Path(f).with_suffix(".pdf")) for f in spec["inputs"]]
        if text.count(r"\includepdf") != len(refs) or refs != expected:
            raise ValueError("score.tex assembly order or options differ")
        for name in spec["inputs"]:
            resource(name)
    except ValueError as error:
        result["issues"].append(str(error))
