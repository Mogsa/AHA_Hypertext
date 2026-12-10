"""Run the checks behind each requirement and write the results into features.json.

    python tools/verify.py                      # T0 unit tests and T1 browser checks
    python tools/verify.py --t2 walk.json       # also read a T2 report from browser_test/walk.py --out
    python tools/verify.py --skip-t1            # T0 only (no Chrome)

This is the only thing that may write `passes` in features.json. Each feature
keeps a result per tier ("T0", "T1", "T2"); a tier that was not run this time
keeps its last result. A feature passes only when every tier it has checks in
has run and passed. The exit code is 1 when any T0 or T1 check failed, or a
check named in features.json was not found in the run's output.
"""

from __future__ import annotations

import argparse
import datetime as dt
import fnmatch
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FEATURES = ROOT / "features.json"


def run_t0() -> dict[str, bool]:
    out = subprocess.run(
        ["uv", "run", "pytest", "-q", "-rA", "-p", "no:cacheprovider"],
        cwd=ROOT / "server",
        capture_output=True,
        text=True,
    ).stdout
    results: dict[str, bool] = {}
    for line in out.splitlines():
        m = re.match(r"(PASSED|FAILED|ERROR) (\S+::\S+)", line)
        if m:
            results[m.group(2)] = m.group(1) == "PASSED"
    print(f"T0: {sum(results.values())} of {len(results)} passed")
    return results


def run_t1() -> dict[str, bool]:
    proc = subprocess.run(
        ["uv", "run", "--with", "playwright", "python", "../browser_test/run.py"],
        cwd=ROOT / "server",
        capture_output=True,
        text=True,
        env=os.environ,
    )
    results: dict[str, bool] = {}
    for line in proc.stdout.splitlines():
        if line.startswith(("PASS  ", "FAIL  ")):
            results[line[6:]] = line.startswith("PASS")
    if proc.returncode and not results:
        # The browser never started (most often: no Chrome at $CHROME). That says nothing about
        # the features, so stop before writing features.json rather than mark them all failing.
        print(proc.stdout[-2000:], proc.stderr[-2000:], sep="\n", file=sys.stderr)
        sys.exit("T1 did not run, so features.json was left as it was. Set CHROME to a Chrome that loads unpacked extensions (see CLAUDE.md).")
    print(f"T1: {sum(results.values())} of {len(results)} passed")
    return results


def read_t2(path: Path, allow_fake: bool = False) -> list[tuple[str, str]]:
    """Rows of (step, PASS|FAIL|NOTE) from a walk.py or journey.py JSON report.

    A report from --fake (stand-ins) or from a replayed run proves nothing about real Claude on
    real pages, so it is refused unless allow_fake is set (only for testing this script)."""
    data = json.loads(path.read_text())
    if isinstance(data, list):  # walk.py reports before December 2026 were a bare list of rows
        data = {"rows": data, "fake": None}
    if not allow_fake and (data.get("fake") is not False or data.get("replay") == "replay"):
        sys.exit(f"{path} is not a live T2 run (made with --fake, replayed, or too old to say). Run the journey live.")
    return [(row[1], row[2]) for row in data["rows"]]


def t2_check(pattern: str, rows: list[tuple[str, str]]) -> bool | None:
    """A T2 check passes when at least one step matches it and none of them failed."""
    marks = [mark for step, mark in rows if fnmatch.fnmatchcase(step, pattern) and mark != "NOTE"]
    if not marks:
        return None
    return all(m == "PASS" for m in marks)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--skip-t1", action="store_true", help="do not run the browser checks")
    ap.add_argument("--t2", type=Path, help="a walk.py or journey.py JSON report to read T2 results from")
    ap.add_argument("--allow-fake", action="store_true", help="accept a --fake or replayed T2 report (to test this script only)")
    args = ap.parse_args()

    data = json.loads(FEATURES.read_text())
    t0 = run_t0()
    t1 = None if args.skip_t1 else run_t1()
    t2 = read_t2(args.t2, args.allow_fake) if args.t2 else None
    now = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")

    broken = False
    for feature in data["features"]:
        tiers = feature.setdefault("tiers", {})
        failing = []
        for tier in ("T0", "T1", "T2"):
            checks = [c.split(":", 1)[1] for c in feature["checks"] if c.startswith(tier + ":")]
            if not checks:
                tiers.pop(tier, None)
                continue
            if tier == "T0":
                got = [t0.get(c) for c in checks]
            elif tier == "T1":
                if t1 is None:
                    continue
                got = [t1.get(c) for c in checks]
            else:
                if t2 is None:
                    tiers.setdefault(tier, None)
                    continue
                got = [t2_check(c, t2) for c in checks]
            for check, ok in zip(checks, got, strict=True):
                if ok is not True:
                    failing.append(f"{tier}:{check}" + ("  (not found in the run)" if ok is None else ""))
                    if tier != "T2":
                        broken = True
            tiers[tier] = all(ok is True for ok in got)
        feature["passes"] = bool(tiers) and all(v is True for v in tiers.values())
        feature["last_run"] = now
        mark = "PASS" if feature["passes"] else "----"
        waiting = [t for t, v in tiers.items() if v is None]
        print(f"{mark}  {feature['id']:4} {feature['title']}" + (f"  (waiting on {', '.join(waiting)})" if waiting else ""))
        for f in failing:
            print(f"        failing: {f}")

    FEATURES.write_text(json.dumps(data, indent=2) + "\n")
    sys.exit(1 if broken else 0)


if __name__ == "__main__":
    main()
