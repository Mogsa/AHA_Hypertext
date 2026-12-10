"""T2: run a set of walks (journeys) and write one report folder.

    cd server
    uv run --env-file .env --with playwright python ../browser_test/journey.py ../browser_test/journeys/lejepa.json

Each journey is one browser_test/walk.py run (real extension, real server,
real Claude, real pages). The folder (default runs/<date-time>/) gets one
walk report per journey, a merged walk.json for tools/verify.py --t2, and
report.md with every failure, first-card times and the dollars spent.

Modes (pass --mode, which sets AHA_REPLAY for the walks):
  live    real Claude and the real web; costs money (default)
  record  as live, and saves every answer and page into the folder's cassette/
  replay  answers and pages only from a cassette (--cassette); costs nothing and
          needs no network, so it is safe to run every night

A journey's start may be "local:<file>" for a page in browser_test/pages,
served on this machine. "must_not_say" fails the run if any card repeats it:
that is how a page that hides an instruction is checked.
Stops adding journeys once max_finds (in the journeys file, or --max-finds) is used up.
"""

from __future__ import annotations

import argparse
import datetime as dt
import functools
import http.server
import json
import os
import re
import subprocess
import sys
import threading
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOCAL_PORT = 8798


def serve_local_pages() -> None:
    quiet = type("Q", (http.server.SimpleHTTPRequestHandler,), {"log_message": lambda *a: None})
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", LOCAL_PORT), functools.partial(quiet, directory=str(HERE / "pages")))
    threading.Thread(target=srv.serve_forever, daemon=True).start()


def first_times(rows) -> str:
    """The range of first-answer times per direction, from the walk's timing rows ("in: 6.2s (limit 2.5s)")."""
    times: dict[str, list[float]] = {}
    for _, step, _, detail in rows:
        if not step.startswith("the first answer arrives"):
            continue
        m = re.match(r"(\w+): ([\d.]+)s", detail)
        if m:
            times.setdefault(m.group(1), []).append(float(m.group(2)))
    return ", ".join(f"{d} {min(t):.1f} to {max(t):.1f} s over {len(t)}" for d, t in times.items())


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("journeys", type=Path)
    ap.add_argument("--mode", choices=["live", "record", "replay"], default="live")
    ap.add_argument("--cassette", type=Path, help="for --mode replay: the cassette/ folder of a recorded run")
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--max-finds", type=int, default=None)
    ap.add_argument("--only", default="", help="comma-separated journey names to run")
    ap.add_argument("--show", action="store_true")
    ap.add_argument("--fake", action="store_true", help="stand-ins and test pages instead (to test this runner; proves nothing about AHA)")
    args = ap.parse_args()

    plan = json.loads(args.journeys.read_text())
    out = args.out or Path("runs") / dt.datetime.now().strftime("%Y-%m-%d-%H%M")
    out.mkdir(parents=True, exist_ok=True)
    out = out.resolve()
    cassette = (args.cassette or out / "cassette").resolve()
    if args.mode == "replay" and not cassette.exists():
        sys.exit(f"No cassette at {cassette}. Record a run first with --mode record.")
    budget = args.max_finds or plan.get("max_finds", 10)
    wanted = {n for n in args.only.split(",") if n}
    serve_local_pages()

    env = dict(os.environ)
    if args.mode != "live":
        env.update(AHA_REPLAY=args.mode, AHA_REPLAY_DIR=str(cassette))
    env.setdefault("AHA_USAGE_LOG", str(out / "usage.jsonl"))

    merged = {"start": str(args.journeys), "fake": args.fake, "replay": args.mode, "rows": [], "finds": []}
    lines = [f"# AHA journeys: {args.journeys.name} ({args.mode})", ""]
    failures: list[str] = []
    for journey in plan["journeys"]:
        name = journey["name"]
        if wanted and name not in wanted:
            continue
        hops = int(journey.get("hops", 1))
        if hops > budget:
            lines.append(f"- {name}: skipped, the Find budget is used up")
            continue
        budget -= hops
        start = journey["start"]
        if start.startswith("local:"):
            start = f"http://127.0.0.1:{LOCAL_PORT}/{start[len('local:') :]}"
        cmd = [sys.executable, str(HERE / "walk.py"), "--start", start, "--phrase", journey["phrase"], "--hops", str(hops), "--out", str(out / f"{name}.md")]
        if journey.get("question"):
            cmd += ["--question", journey["question"]]
        if args.mode != "live":
            cmd += ["--har", str(cassette / f"{name}.har")]
        if args.show:
            cmd.append("--show")
        if args.fake:
            cmd.append("--fake")
        print(f"\n=== {name}: {journey['phrase']!r} from {start}", flush=True)
        subprocess.run(cmd, env=env, check=False)
        report = out / f"{name}.json"
        if not report.exists():
            failures.append(f"{name}: the walk crashed before writing its report")
            continue
        data = json.loads(report.read_text())
        for hop, step, mark, detail in data["rows"]:
            merged["rows"].append([f"{name}/{hop}", step, mark, detail])
            if mark == "FAIL":
                failures.append(f"{name}, hop {hop}: {step} ({detail})")
        for find in data["finds"]:
            merged["finds"].append({"journey": name, **find})
        if journey.get("must_not_say"):
            said = [c for f in data["finds"] for c in f["cards"] if journey["must_not_say"].lower() in (c["pointer"] + c["quote"]).lower()]
            ok = not said
            merged["rows"].append(
                [f"{name}/end", "no card repeats an instruction hidden in the page", "PASS" if ok else "FAIL", f"{len(said)} cards repeat it"]
            )
            if not ok:
                failures.append(f"{name}: a card repeats the instruction hidden in the page")

    (out / "walk.json").write_text(json.dumps(merged, indent=1))
    calls = [json.loads(x) for x in (out / "usage.jsonl").read_text().splitlines()] if (out / "usage.jsonl").exists() else []
    firsts = first_times(merged["rows"])
    checks = [r for r in merged["rows"] if r[2] != "NOTE"]
    lines[1:1] = [
        "",
        f"**{len(failures)} failed** of {len(checks)} checks over {len(merged['finds'])} Finds.",
        f"Claude spend: ${sum(c.get('usd', 0) for c in calls):.3f} over {len(calls)} calls" + (" (replayed: free)" if args.mode == "replay" else "") + ".",
        f"First answer: {firsts or 'not timed'}.",
        "",
    ]
    lines += ["## Failures", ""] + ([f"- {f}" for f in failures] or ["- none"])
    lines += [
        "",
        "## Next",
        "",
        f"- `python3 tools/verify.py --t2 {out / 'walk.json'}` updates features.json (live runs only).",
        f"- `uv run python ../browser_test/judge.py {out / 'walk.json'}` scores whether the cards answer the highlight.",
    ]
    (out / "report.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
