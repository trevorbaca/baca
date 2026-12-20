#! /usr/bin/env python
"""Rebuild numbered score sections and compare tracked outputs with the Git index."""

import argparse
import collections
import datetime
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import time


def _git(directory, *args):
    result = subprocess.run(
        ["git", *args], cwd=directory, capture_output=True, check=False
    )
    if result.returncode:
        raise RuntimeError(
            result.stderr.decode(errors="replace").strip() or "Git failed"
        )
    return result.stdout


def _snapshot(path):
    try:
        stat = path.stat()
    except FileNotFoundError:
        return None
    return stat.st_ino, stat.st_mtime_ns, stat.st_size


def _check_file(path, before, tracked):
    after = _snapshot(path)
    if after is None or not path.is_file():
        state = "missing"
    elif not after[2]:
        state = "empty"
    elif before == after:
        state = "stale"
    else:
        state = "fresh"
    comparison = "untracked"
    if tracked:
        comparison = "unavailable"
        if state != "missing":
            expected = _git(path.parent, "cat-file", "blob", f":./{path.name}")
            comparison = "same" if expected == path.read_bytes() else "changed"
    return dict(state=state, comparison=comparison)


def _run(section, result):
    tail = collections.deque(maxlen=20)
    with tempfile.TemporaryDirectory() as tmp:
        events = pathlib.Path(tmp) / "lilypond.jsonl"
        events.touch()
        with subprocess.Popen(
            result["command"],
            cwd=section,
            env=dict(
                os.environ, BACA_LILYPOND_RESULTS=str(events), PYTHONUNBUFFERED="1"
            ),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
        ) as process:
            for line in process.stdout:
                print(line, end="", flush=True)
                tail.append(line.rstrip()[:500])
            result["returncode"] = process.wait()
        if result["returncode"]:
            result["output_tail"] = list(tail)
            result["issues"].append(f"music.py exited {result['returncode']}")
        for line in events.read_text(encoding="utf-8").splitlines():
            event = json.loads(line)
            result["lilypond"].append(event)
            if event["returncode"]:
                result["issues"].append(
                    f"LilyPond exited {event['returncode']} for {event['source']} "
                    f"(log: {event['log']})"
                )


def _test_section(section, python_only):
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
    result = dict(
        section=section.name,
        directory=str(section),
        command=command,
        returncode=None,
        files={},
        lilypond=[],
        issues=[],
        status="error",
    )
    start = time.monotonic()
    try:
        tracked = set(os.fsdecode(_git(section, "ls-files", "-z")).split("\0"))
        names = ["music.ily", "music.ly"]
        if not python_only:
            names.append("music.pdf")
        layout = section / "layout.ily"
        if layout.exists() or layout.name in tracked:
            names.append(layout.name)
        before = {name: _snapshot(section / name) for name in names}
        if not (section / "music.py").is_file():
            result["issues"].append("music.py missing")
        else:
            _run(section, result)
        if layout.exists() and layout.name not in before:
            before[layout.name] = None
        for name, snapshot in before.items():
            path = section / name
            check = _check_file(path, snapshot, name in tracked)
            result["files"][name] = check
            if check["state"] != "fresh":
                result["issues"].append(f"{name} {check['state']}")
            if check["comparison"] == "changed":
                result["issues"].append(f"{name} changed")
                diff = _git(
                    section,
                    "diff",
                    "--no-color",
                    "--no-ext-diff",
                    "--no-textconv",
                    "--",
                    name,
                )
                preview = diff.decode(errors="replace").splitlines()[:30]
                check["diff_preview"] = preview
                print("\n".join(preview))
        result["status"] = "fail" if result["issues"] else "pass"
    except (OSError, RuntimeError, ValueError) as error:
        result["issues"].append(str(error))
    result["elapsed_seconds"] = round(time.monotonic() - start, 3)
    return result


def _write_report(path, report):
    if path is None:
        return
    # Keep the most recent complete snapshot readable during the next write.
    with tempfile.TemporaryDirectory(dir=path.parent) as directory:
        temp = pathlib.Path(directory) / "report.json"
        temp.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        temp.replace(path)


def _display(result):
    label = result["status"].upper()
    if sys.stdout.isatty() and "NO_COLOR" not in os.environ:
        color = 32 if label == "PASS" else 31
        label = f"\033[1;{color}m{label}\033[0m"
    files = result["files"]
    detail = " | ".join(result["issues"])
    if not detail:
        same = sum(f["comparison"] == "same" for f in files.values())
        detail = f"{len(files)} fresh files, {same} matched Git"
    print(f"{label}  {result['section']}  {result['elapsed_seconds']:.3f}s  {detail}")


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
    parser.add_argument(
        "--json",
        type=pathlib.Path,
        metavar="FILE",
        help="Write an incremental JSON report, relative to the starting directory.",
    )
    args = parser.parse_args()
    report = dict(
        schema="baca.sections.v1",
        started_at=datetime.datetime.now().astimezone().isoformat(),
        python_only=args.do_not_call_lilypond,
        expected_sections=[],
        sections=[],
        complete=False,
        exit_code=None,
    )
    initialized = False
    try:
        if args.json and args.json.exists() and args.json.stat().st_size:
            previous = json.loads(args.json.read_text(encoding="utf-8"))
            if (
                not isinstance(previous, dict)
                or previous.get("schema") != "baca.sections.v1"
            ):
                raise RuntimeError(f"Refusing to replace unrelated file {args.json}")
        _write_report(args.json, report)
        initialized = True
        root = pathlib.Path(
            os.fsdecode(_git(None, "rev-parse", "--show-toplevel")).strip()
        )
        directory = root / "source" / root.name / "sections"
        sections = sorted(
            p for p in directory.iterdir() if p.is_dir() and p.name[0].isdigit()
        )
        report.update(
            score=root.name,
            root=str(root),
            expected_sections=[s.name for s in sections],
        )
        if not sections:
            raise RuntimeError(f"No numbered sections in {directory}")
        _write_report(args.json, report)
        start = time.monotonic()
        for i, section in enumerate(sections, 1):
            print(
                f"\n[{i}/{len(sections)}] {root.name} / section {section.name}",
                flush=True,
            )
            result = _test_section(section, args.do_not_call_lilypond)
            report["sections"].append(result)
            _display(result)
            _write_report(args.json, report)
        counts = collections.Counter(r["status"] for r in report["sections"])
        code = 2 if counts["error"] else int(bool(counts["fail"]))
        report.update(
            elapsed_seconds=round(time.monotonic() - start, 3),
            complete=code != 2,
            exit_code=code,
            summary={k: counts[k] for k in ("pass", "fail", "error")},
        )
        _write_report(args.json, report)
        print(
            f"\n{root.name}: {counts['pass']}/{len(sections)} sections passed, "
            f"{counts['fail']} failed, {counts['error']} incomplete"
        )
        for result in report["sections"]:
            if result["status"] != "pass":
                _display(result)
        return code
    except (OSError, RuntimeError, ValueError, KeyboardInterrupt) as error:
        message = "Interrupted" if isinstance(error, KeyboardInterrupt) else str(error)
        print(f"Could not complete section tests: {message}", file=sys.stderr)
        if initialized:
            report.update(complete=False, exit_code=2, error=message)
            try:
                _write_report(args.json, report)
            except OSError as write_error:
                print(f"Could not save report: {write_error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
