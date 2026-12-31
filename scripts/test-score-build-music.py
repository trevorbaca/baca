#! /usr/bin/env python
"""Rebuild or verify every *-score directory from the score's builds directory."""

import argparse
import os
import pathlib
import sys

import _assembly
import _regression as regression

INTERPRETER = pathlib.Path(__file__).resolve().with_name("interpret-build-music.py")


def _discover(root, assemblies, sections_report):
    directory = pathlib.Path.cwd()
    if directory.name != "builds":
        raise RuntimeError("Must run from the builds directory.")
    builds = sorted(p for p in directory.glob("*-score") if p.is_dir())
    assemblies.update(_assembly.inventory(root, builds, sections_report))
    if not builds:
        raise RuntimeError(f"No score builds in {directory}")
    return builds


def _step(build, result, script):
    step = dict(
        command=[sys.executable, str(script)], returncode=None, lilypond=[], issues=[]
    )
    result["steps"].append(step)
    regression.run(build, step)
    result["issues"].extend(step["issues"])
    return step


def _test_build(build, result, assemblies):
    result["steps"] = []
    if build.name in assemblies:
        return _assembly.check(build.parents[3], build, assemblies[build.name], result)
    source = build / "music.ly"
    if not source.is_file():
        result["issues"].append("music.ly missing")
        return
    if not source.stat().st_size:
        result["issues"].append("music.ly empty")
        return
    tracked = set(os.fsdecode(regression.git(build, "ls-files", "-z")).split("\0"))
    if (build / "layout.py").is_file():
        layout = build / "layout.ily"
        before = regression.snapshot(layout)
        step = _step(build, result, "layout.py")
        regression.check_output(layout, before, tracked, result)
        if step["returncode"] or result["files"]["layout.ily"]["state"] != "fresh":
            result["issues"].append(
                "Compilation skipped because layout generation failed"
            )
            return
    elif "layout.py" in tracked:
        result["issues"].append("layout.py missing")
        return
    pdf = build / "music.pdf"
    before = regression.snapshot(pdf)
    step = _step(build, result, INTERPRETER)
    regression.check_output(pdf, before, tracked, result)
    if not step["returncode"] and not any(
        build / event["source"] == source for event in step["lilypond"]
    ):
        raise RuntimeError("No LilyPond result recorded for music.ly")


def main():
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog="Exit 0 for success, 1 for discrepancies, 2 for incomplete checks.",
    )
    parser.add_argument(
        "--sections-report",
        type=pathlib.Path,
        metavar="FILE",
        help="Full section report from this run for generated PDF assemblies.",
    )
    regression.add_report_option(parser)
    args = parser.parse_args()
    assemblies = {}
    return regression.run_suite(
        args.json,
        "build",
        lambda root: _discover(root, assemblies, args.sections_report),
        lambda build, result: _test_build(build, result, assemblies),
    )


if __name__ == "__main__":
    sys.exit(main())
