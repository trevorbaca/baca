#! /usr/bin/env python
"""Rebuild numbered score sections and compare tracked outputs with the Git index."""

import argparse
import hashlib
import os
import sys
import tomllib

import _regression as regression


def _discover(root, standalone):
    directory = root / "source" / root.name / "sections"
    sections = sorted(
        p for p in directory.iterdir() if p.is_dir() and p.name[0].isdigit()
    )
    if not sections:
        raise RuntimeError(f"No numbered sections in {directory}")
    config = root / "pyproject.toml"
    if config.exists():
        score = tomllib.loads(config.read_text()).get("tool", {}).get("score", {})
        if not isinstance(score, dict):
            raise ValueError("Invalid tool.score table")
        names = score.get("standalone-sections", [])
        available = {section.name for section in sections}
        if (
            not isinstance(names, list)
            or not all(isinstance(name, str) and name in available for name in names)
            or len(names) != len(set(names))
        ):
            raise ValueError("Invalid tool.score.standalone-sections in pyproject.toml")
        standalone.update(names)
    return sections


def _test_section(section, result, python_only, standalone):
    command = [
        sys.executable,
        "music.py",
        "--also-untagged",
        "--layout",
        "--log-timing",
        "--pdf",
    ]
    if python_only:
        command.append("--do-not-call-lilypond")
    result.update(command=command, returncode=None, lilypond=[])
    tracked = set(os.fsdecode(regression.git(section, "ls-files", "-z")).split("\0"))
    names = ["music.ly"] if standalone else ["music.ily", "music.ly"]
    if not python_only:
        names.append("music.pdf")
    layout = section / "layout.ily"
    if layout.exists() or layout.name in tracked:
        names.append(layout.name)
    before = {name: regression.snapshot(section / name) for name in names}
    if not (section / "music.py").is_file():
        result["issues"].append("music.py missing")
    else:
        regression.run(section, result)
    if layout.exists() and layout.name not in before:
        before[layout.name] = None
    for name, snapshot in before.items():
        path = section / name
        regression.check_output(path, snapshot, tracked, result)
    if standalone and not python_only and not result["issues"]:
        source = section / "music.ly"
        if not any(section / event["source"] == source for event in result["lilypond"]):
            raise RuntimeError("No LilyPond result recorded for music.ly")
    if not python_only and not result["issues"]:
        with (section / "music.pdf").open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        result["files"]["music.pdf"]["sha256"] = digest


def main():
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog="Exit 0 for success, 1 for discrepancies, 2 for incomplete checks.",
    )
    parser.add_argument(
        "--do-not-call-lilypond",
        action="store_true",
        help="Request Python-only builds and skip PDF checks.",
    )
    regression.add_report_option(parser)
    args = parser.parse_args()
    standalone = set()
    return regression.run_suite(
        args.json,
        "section",
        lambda root: _discover(root, standalone),
        lambda section, result: _test_section(
            section, result, args.do_not_call_lilypond, section.name in standalone
        ),
        python_only=args.do_not_call_lilypond,
    )


if __name__ == "__main__":
    sys.exit(main())
