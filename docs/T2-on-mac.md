# Running T2 (real Claude, real pages) on Morgan's Mac

T2 is the LeJEPA journey: about 10 Finds, from `arxiv.org/html/2511.08544`
outward, plus one Wikipedia page and one local page that hides an instruction.
It checks with code that every quote is word for word on its page, that Go
there and Follow land on the quote, that highlights come back after a reload,
that links show from both ends, that the map holds every page, how long the
first card took (limit 2.5 s), and what each Find cost. It runs here, not in the
cloud, because the cloud's proxy blocks arXiv and most of the web.

Expected cost: roughly $1 to $3 per live run (about three Claude calls and two
web searches per Find). `AHA_DAILY_USD` stops it at a ceiling you choose.

## Once

```bash
cd ~/Desktop/Brown/AHA_Hypertext
git fetch origin && git switch main && git pull      # after the PRs are merged
cd server
uv sync
uv run --with playwright python -m playwright install chromium
```

Everyday Chrome (137 and later) ignores `--load-extension`, so the run uses
Playwright's Chromium. Put its path in your shell profile:

```bash
echo "export CHROME=\"$(uv run --with playwright python -c 'from playwright.sync_api import sync_playwright as s; p = s().start(); print(p.chromium.executable_path); p.stop()')\"" >> ~/.zshrc
source ~/.zshrc
```

## Each run

Stop your own AHA server first (the run starts its own on port 8765, with a
throwaway map, so your map is untouched). Then, from `server/`:

```bash
AHA_DAILY_USD=3 uv run --env-file .env --with playwright python ../browser_test/journey.py \
    ../browser_test/journeys/lejepa.json --mode record
```

It prints the report and writes `runs/<date-time>/`: `report.md`, one report
per journey, `walk.json`, `usage.jsonl` and `cassette/` (every page and every
Claude answer). Add `--show` to watch the browser.

Then record the results against the spec (from the repo root):

```bash
cd .. && python3 tools/verify.py --t2 server/runs/<date-time>/walk.json
```

That marks R1, R2, R3, R6, R8 and R9 as passing or failing in features.json.
Commit features.json on a branch if you want the result kept.

## Free repeat runs

A recorded run can be replayed with no network and no cost, which is what a
nightly run should do (it catches code that breaks, not pages that change):

```bash
uv run --with playwright python ../browser_test/journey.py ../browser_test/journeys/lejepa.json \
    --mode replay --cassette runs/<date-time>/cassette
```

Replayed runs are not timed and `verify.py` will not count them as T2.
Record a fresh live run about once a week.

## Calibrating the judge (once, about 20 minutes)

```bash
uv run python ../browser_test/judge.py --todo runs/<date-time>/walk.json
```

Open `runs/<date-time>/gold-todo.jsonl`, set `"good": true` or `false` on 20
to 30 cards (is this quote what you'd want to read when stuck on those words?),
and save it as `browser_test/journeys/gold.jsonl`. Then:

```bash
uv run --env-file .env python ../browser_test/judge.py --gold ../browser_test/journeys/gold.jsonl
uv run --env-file .env python ../browser_test/judge.py runs/<date-time>/walk.json
```

The first says how often the judge agrees with you. If it is under about 80%,
the rubric in `judge.py` needs work before its scores mean anything.

## Screenshot baselines for this Mac (once)

```bash
uv run --with playwright --with pillow --with axe-playwright-python python ../browser_test/visual.py
open /tmp/aha-visual          # look at the shots
AHA_UNLOCK=1 uv run --with playwright --with pillow --with axe-playwright-python python ../browser_test/visual.py --accept
```

## Held-out journeys

Agents can read everything in the repo, so a journey they should never tune
for has to live outside it. Keep one in `~/.aha/heldout.json` (same format as
`lejepa.json`) and run it the same way.
