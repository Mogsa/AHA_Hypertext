# AHA: rules for agents working in this repo

AHA is reading augmentation in Chrome: a reader highlights words on any page,
and AHA shows real quotes that explain them, from the page itself and from
elsewhere, checked word for word. It is a thin Chrome extension (JS, Manifest
V3) plus a local Python server on 127.0.0.1:8765. It only adds to Chrome.

- What AHA must do: [SPEC.md](SPEC.md) (requirements R1 to R12, and what is out of scope).
- Which test proves each requirement, and whether it passes: [features.json](features.json).
- Why, and the history: [PLAN.md](PLAN.md). How to run it: [README.md](README.md).
- What the last agent did and what to run first: [PROGRESS.md](PROGRESS.md).

## The four moves and the three rules

AHA has four moves: **Highlight**, **Stretch**, **Follow** (with Back) and the
**Map**. A feature that is not one of these is not in AHA without Morgan's yes.

1. AHA points and never replaces. A quote is shown only if it is word for word
   in its source. The model adds one line. The only exception is a fallback
   labelled as AHA's own words when no quote exists.
2. "In this page" and "Elsewhere" stay separate.
3. Everything saves itself. No pin button, nothing to organise.

Never loosen the word-for-word check (`server/aha/text.py`). It is also what
limits damage from instructions hidden in web pages.

## Layout

| Path | What | Lane |
|---|---|---|
| `server/aha/` | Python server: `find.py` cards, `text.py` quote check, `llm.py` the only Claude caller, `web.py` fetching, `graph.py` SQLite links, `server.py` HTTP | server |
| `extension/` | Chrome extension: `content.js` page layer, `sidepanel.*` panel, `background.js`, `map.*`, `reader.*` PDF reader | extension |
| `server/tests/` | T0 unit tests (pytest, stand-ins, no network) | locked |
| `browser_test/` | T1 `run.py` (real extension, stand-in server) and T2 `walk.py` (real Claude, real pages) | locked |
| `tools/verify.py` | Runs T0 and T1 (and reads a T2 report) and writes `passes` in features.json | locked |

## Commands

```bash
cd server
uv sync
uv run pytest -q                                          # T0: unit tests, under 10 s
uv run --with playwright python ../browser_test/run.py    # T1: real extension in Chrome, about 1 min
cd .. && python3 tools/verify.py                          # T0 + T1, then updates features.json
```

Design (rules in [DESIGN.md](DESIGN.md); colours and fonts only from `extension/tokens.css`):

```bash
cd server && uv run --with playwright --with pillow --with axe-playwright-python python ../browser_test/visual.py
```

It shoots every panel state and compares with `browser_test/baselines/<machine>/`.
A changed shot is a visible change: put before and after in the PR and ask
Morgan. Agents never accept baselines. Reviewers live in `.claude/agents/`:
`spec-reviewer` and `code-reviewer` on every PR, `design-reviewer` on any visible change.

Lint (CI runs the same on every PR, see `.github/workflows/checks.yml`):

```bash
cd server && uv run ruff check .. && uv run ruff format --check .. && uv run pyright
cd .. && npm ci && npx biome lint extension && npx stylelint "extension/**/*.css" && npm run typecheck
```

`npm run typecheck` reads the extension's JS with the TypeScript checker (`jsconfig.json`; nothing is compiled).
T0 runs it too, but only where `node_modules` is there, so today no CI job runs it: the tests job has no
`npm ci` and the workflow is locked. Adding `npm run typecheck` to the lint job is Morgan's edit.

Rules the tests keep, so you hear about a break at once (all in `server/tests/`, all part of T0):

- `test_boundaries.py`: which module may import which (`LAYERS`), only `llm.py` talks to Claude, only `web.py`
  and `sources.py` go on the network, a checked quote is made only in `text.py`, and no top-level name is unused.
  A new module needs a line in `LAYERS`.
- `test_card_rules.py`: a quote card needs a quote that went through `text.checked_quote`, an own-words card
  cannot carry one, and `find.find` raises `RuleBroken` instead of showing a card that breaks a rule.
- `test_contract.py`: the card fields, groups, verdicts, addresses and stream lines the extension uses are the
  ones the server gives. Change one side and this names the other.
- `test_text_properties.py`: the word-for-word check on hundreds of made-up texts (Hypothesis, same cases every run).

`server/tests/test_manifest.py` pins the extension's permissions; changing it needs Morgan's yes.

The browser test needs a Chrome that still loads unpacked extensions from the
command line: Chrome for Testing or Playwright's Chromium, set with `CHROME=`.
Everyday branded Chrome (137 and later) ignores `--load-extension`.

T2 (`browser_test/journey.py` running `walk.py` over
`browser_test/journeys/lejepa.json`) spends real Claude calls and needs the open
web. It runs on Morgan's Mac, not in the cloud: the cloud proxy blocks arXiv and
most outside hosts. Steps: [docs/T2-on-mac.md](docs/T2-on-mac.md). A recorded run
replays for free (`--mode replay`); `browser_test/judge.py` scores whether cards
answer the highlight. Every Claude call is logged with its cost in
`~/.aha/usage.jsonl` (`server/aha/usage.py`); `AHA_DAILY_USD` sets a ceiling.

## Never do these

- Never edit or delete a test, a screenshot baseline, `features.json`'s
  `passes`, or SPEC.md to get green. Fix the code. New tests go in new files.
- Never write `passes` in features.json by hand. Only `tools/verify.py` does.
- Never push to `main`, force-push, or rewrite someone else's branch.
- Never add an extension permission or host permission without Morgan's yes.
- Never use `alert()`, `confirm()` or `prompt()`. Show messages in the panel.
- Never commit `server/.env` or any key.
- Never special-case a test page or the LeJEPA paper in product code.

## Hooks

`.claude/settings.json` runs these for every agent, local or cloud:

- Before an edit: locked files (SPEC.md, features.json, tools/verify.py, lint
  configs, hooks, workflows, baselines, existing tests) are refused. A new
  test file is fine. Morgan starts a test task with `AHA_UNLOCK=1`.
- Before a shell command: no push to main, no force-push, no `rm -r` outside
  the checkout, no shell writes to locked files.
- After an edit: Ruff, Biome or Stylelint on that file; leftovers come back to you.
- On stop: T0, and T1 if code changed, must pass. It gives up after two
  blocks in a row; then say in the PR what still fails. `AHA_STOP_GATE=off`
  turns it off for an interactive session.

`.worktreeinclude` copies `server/.env` into new worktrees.

## How to work

1. Start from fresh main: `git fetch origin main`, branch from `origin/main`,
   run T0 and T1 before changing anything, so you find the last agent's
   breakage before adding your own.
2. One task is one requirement, one branch, one worktree. Open a draft PR
   within 15 minutes; the open draft PR is the claim. Push after every green
   commit. Unpushed work older than 30 minutes is a bug.
3. Stay in your lane (`server/aha/` or `extension/`). At most two builders at
   once, one per lane. If the server and extension both change (a new card
   field), land the JSON shape and a contract test first.
4. Keep PRs small. If main moves, merge main in and run the gates again.
5. Before you say a task is done, run `python3 tools/verify.py` and paste its
   summary in the PR. Say what you did not verify, especially anything that
   only T2 can check (real Claude, real pages, speed, cost).
6. Update PROGRESS.md at the end of every session: what changed, what is half
   done, what the next agent should run first.

## When to stop

- The same failure three times: stop, write what you tried in PROGRESS.md,
  leave the PR as a draft with the failing output, and ask.
- No green commit in 45 minutes of work: stop and report.
- 80% of the budget spent: finish the step, push, report.
- A retry is allowed once for a flaky step. A flaky check is quarantined in a
  PR with an issue, never deleted.

## Ask Morgan first

Ask, with one recommended answer, before: anything outside the four moves or
the three rules; any visible change (new screenshot baselines); new
permissions; a new paid service or a higher budget cap; changing SPEC.md, the
judge rubric or the gold set; deleting saved data or changing the graph schema
without a migration; merging to main.

Decide alone: how to build a requirement already in SPEC.md, refactors with no
visible change and green gates, new tests in new files, patch updates of
dependencies, fixing code that a test catches, opening and updating your own
PRs, picking the next unclaimed task.

## Style

- Python 3.11+, managed with `uv`. Short functions, plain names, docstrings
  that say what and why. One file talks to Claude: `server/aha/llm.py`.
- Extension code is plain JS with no build step and no framework.
- Comments, UI text and docs are plain English in full sentences. UI text
  speaks to the reader, not about the code.
