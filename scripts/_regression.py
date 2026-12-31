"""Shared command execution, file checks and incremental regression reports."""

import collections
import datetime
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import time


def git(directory, *args):
    result = subprocess.run(
        ["git", *args], cwd=directory, capture_output=True, check=False
    )
    if result.returncode:
        raise RuntimeError(
            result.stderr.decode(errors="replace").strip() or "Git failed"
        )
    return result.stdout


def snapshot(path):
    try:
        stat = path.stat()
    except FileNotFoundError:
        return None
    return stat.st_ino, stat.st_mtime_ns, stat.st_size


def _check_file(path, before, tracked):
    after = snapshot(path)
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
            expected = git(path.parent, "cat-file", "blob", f":./{path.name}")
            comparison = "same" if expected == path.read_bytes() else "changed"
    return dict(state=state, comparison=comparison)


def _relative(path, directory):
    return os.path.relpath(path, directory) if os.path.isabs(path) else path


def run(directory, result):
    tail = collections.deque(maxlen=20)
    with tempfile.TemporaryDirectory() as tmp:
        events = pathlib.Path(tmp) / "lilypond.jsonl"
        events.touch()
        with subprocess.Popen(
            result["command"],
            cwd=directory,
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
            result["issues"].append(
                f"{pathlib.Path(result['command'][1]).name} exited {result['returncode']}"
            )
        for line in events.read_text(encoding="utf-8").splitlines():
            event = json.loads(line)
            if (
                not isinstance(event, dict)
                or not isinstance(event.get("source"), str)
                or not isinstance(event.get("log"), str)
                or type(event.get("returncode")) is not int
            ):
                raise ValueError("Invalid LilyPond result")
            result["lilypond"].append(event)
            if event["returncode"]:
                result["issues"].append(
                    f"LilyPond exited {event['returncode']} for {_relative(event['source'], directory)} "
                    f"(log: {_relative(event['log'], directory)})"
                )


def check_output(path, before, tracked, result):
    name = path.name
    check = _check_file(path, before, name in tracked)
    result["files"][name] = check
    if check["state"] != "fresh":
        result["issues"].append(f"{name} {check['state']}")
    if check["comparison"] == "changed":
        result["issues"].append(f"{name} changed")
        diff = git(
            path.parent,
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


def _write_report(path, report):
    if path is None:
        return
    # Keep the most recent complete snapshot readable during the next write.
    with tempfile.TemporaryDirectory(dir=path.parent) as directory:
        temp = pathlib.Path(directory) / "report.json"
        temp.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        temp.replace(path)


def _display(result, kind):
    label = result["status"].upper()
    if sys.stdout.isatty() and "NO_COLOR" not in os.environ:
        color = 32 if label == "PASS" else 31
        label = f"\033[1;{color}m{label}\033[0m"
    files = result["files"]
    detail = " | ".join(result["issues"])
    if not detail and result.get("mode") == "assembled":
        detail = f"{len(result['resources'])} inputs verified"
    if not detail:
        same = sum(f["comparison"] == "same" for f in files.values())
        noun = "file" if len(files) == 1 else "files"
        detail = f"{len(files)} fresh {noun}, {same} matched Git"
    print(f"{label}  {result[kind]}  {result['elapsed_seconds']:.3f}s  {detail}")


def add_report_option(parser):
    parser.add_argument(
        "--json",
        type=pathlib.Path,
        metavar="FILE",
        help="Write an incremental JSON report, relative to the starting directory.",
    )


def run_suite(path, kind, discover, test, **metadata):
    plural = kind + "s"
    expected = "expected_" + plural
    report = dict(
        schema=f"baca.{plural}.v1",
        started_at=datetime.datetime.now().astimezone().isoformat(),
        complete=False,
        exit_code=None,
        **metadata,
    )
    report[expected] = []
    report[plural] = []
    initialized = False
    try:
        if path and path.exists() and path.stat().st_size:
            previous = json.loads(path.read_text(encoding="utf-8"))
            if (
                not isinstance(previous, dict)
                or previous.get("schema") != report["schema"]
            ):
                raise RuntimeError(f"Refusing to replace unrelated file {path}")
        _write_report(path, report)
        initialized = True
        root = pathlib.Path(
            os.fsdecode(git(None, "rev-parse", "--show-toplevel")).strip()
        )

        report.update(score=root.name, root=str(root))
        items = discover(root)
        report[expected] = [item.name for item in items]
        _write_report(path, report)
        start = time.monotonic()
        for i, item in enumerate(items, 1):
            print(f"\n[{i}/{len(items)}] {root.name} / {kind} {item.name}", flush=True)
            result = {
                kind: item.name,
                "directory": str(item),
                "files": {},
                "issues": [],
                "status": "error",
            }
            item_start = time.monotonic()
            try:
                test(item, result)
                result["status"] = "fail" if result["issues"] else "pass"
            except (OSError, RuntimeError, ValueError) as error:
                result["issues"].append(str(error))
            result["elapsed_seconds"] = round(time.monotonic() - item_start, 3)
            report[plural].append(result)
            _display(result, kind)
            _write_report(path, report)
        counts = collections.Counter(r["status"] for r in report[plural])
        code = 2 if counts["error"] else int(bool(counts["fail"]))
        report.update(
            elapsed_seconds=round(time.monotonic() - start, 3),
            complete=code != 2,
            exit_code=code,
            summary={k: counts[k] for k in ("pass", "fail", "error")},
        )
        _write_report(path, report)
        print(
            f"\n{root.name}: {counts['pass']}/{len(items)} {plural} passed, "
            f"{counts['fail']} failed, {counts['error']} incomplete"
        )
        for result in report[plural]:
            if result["status"] != "pass":
                _display(result, kind)
        return code
    except (OSError, RuntimeError, ValueError, KeyboardInterrupt) as error:
        message = "Interrupted" if isinstance(error, KeyboardInterrupt) else str(error)
        print(f"Could not complete {kind} tests: {message}", file=sys.stderr)
        if initialized:
            report.update(complete=False, exit_code=2, error=message)
            try:
                _write_report(path, report)
            except OSError as write_error:
                print(f"Could not save report: {write_error}", file=sys.stderr)
        return 2
