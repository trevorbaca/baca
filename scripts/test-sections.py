#! /usr/bin/env python
"""Rebuild numbered score sections and compare tracked outputs with the Git index."""

import argparse
import os
import sys

import _regression as regression


def _discover(root):
    directory = root / "source" / root.name / "sections"
    sections = sorted(
        p for p in directory.iterdir() if p.is_dir() and p.name[0].isdigit()
    )
    if not sections:
        raise RuntimeError(f"No numbered sections in {directory}")
    return sections


def _test_section(section, result, python_only):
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
    names = ["music.ily", "music.ly"]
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
    return regression.run_suite(
        args.json,
        "section",
        _discover,
        lambda section, result: _test_section(
            section, result, args.do_not_call_lilypond
        ),
        python_only=args.do_not_call_lilypond,
    )


if __name__ == "__main__":
    sys.exit(main())
