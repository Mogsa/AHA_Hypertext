# Progress

Agents add a short entry at the top at the end of every session. Newest first.
Keep each entry to: what changed, what is half done, what to run first.

## 2026-12-08: T2 on the Mac, cost log

- Changed: `server/aha/usage.py` (one JSON line per Claude call with an
  estimated cost; `AHA_DAILY_USD` ceiling), `server/aha/replay.py`
  (record/replay of Claude, pages and search engines), `llm.py` routes every
  call through `_send`. `walk.py` now times the first card, logs cost per Find
  and saves the cards. New: `journey.py`, `journeys/lejepa.json` (7 journeys,
  about 10 Finds, one prompt-injection page), `judge.py`, docs/T2-on-mac.md.
- Not verified: no live run yet (the cloud cannot reach arXiv). Record mode,
  replay and the judge were tested only with stand-ins.
- First live run (8 Dec, Morgan's Mac, $1.28): 10 of 43 checks failed, judge 5
  of 11. Real AHA issues: three of six Finds (representation collapse,
  stop-gradient, linear probes) returned no checked quote, only an own-words
  card, although each phrase is on the page; first card took 2.1 to 12.9 s;
  a Wikipedia infobox quote did not land on Go there; two cite calls sent whole
  fetched pages (60% of the cost). Test bug fixed since: walk.py selected the
  arXiv table of contents instead of body text, so the gaussian journey and
  every Follow (R6) never ran.
- Run first: docs/T2-on-mac.md on the Mac.

## 2026-12-08: design layer

- Changed: `extension/tokens.css` holds every colour and font family; the
  panel, map and reader load it first. Stylelint now refuses raw colours and
  font families elsewhere (content.css excepted: it runs inside other pages).
  DESIGN.md (10 rules), `browser_test/visual.py` (29 shots + axe-core),
  baselines for this cloud container in `browser_test/baselines/linux/`, and
  three read-only reviewer agents in `.claude/agents/`.
- Verified: the token move changed 0 of 29 shots; a 1 px padding change
  shows up in 24. axe-core finds nothing serious on the panel or the map.
- Half done: spacing is not tokenised; off-scale values (6, 10, 14 px) remain.
  No baselines yet for Morgan's Mac (`darwin`); the first run there reports NEW.
- Run first: `visual.py` (see CLAUDE.md).

## 2026-12-08: hooks

- Changed: `.claude/settings.json` with four hooks in `.claude/hooks/`
  (protect locked files, guard shell commands, lint the edited file, Stop and
  SubagentStop gate running T0 and T1), `.worktreeinclude`, and
  `server/tests/test_hooks.py` (7 tests).
- Not verified: the hooks inside a live Claude Code session. They were run
  with hand-made hook inputs only.
- Run first: `cd server && uv run pytest -q tests/test_hooks.py`.

## 2026-12-08: lint and CI

- Changed: Ruff (lint + format, `ruff.toml` at the root), Pyright basic on
  `server/aha`, Biome lint for the extension JS, Stylelint for its CSS, a
  manifest-permissions test, and `.github/workflows/checks.yml` (lint, T0 + T1
  through `tools/verify.py` on Playwright's Chromium, gitleaks).
- Held back on purpose: `server/aha/find.py` is excluded from Ruff format and
  two lint rules, and Biome only lints (does not format) the extension, because
  another branch is changing those files. Turn both on after it merges.
- Run first: the lint commands in CLAUDE.md, then `python3 tools/verify.py`.

## 2026-12-08: rules files

- Changed: added CLAUDE.md, SPEC.md (R1 to R12, out of scope), features.json
  (each requirement tied to its existing T0, T1 and T2 checks) and
  `tools/verify.py`, which runs the checks and is the only writer of `passes`.
- State: T0 45 of 45 and T1 51 of 51 pass. R4, R5, R7, R10, R11 and R12 pass.
  R1, R2, R3, R6, R8 and R9 wait on a T2 run on Morgan's Mac. R3's speed
  check ("the first card arrives within 2.5 s") is not in walk.py yet.
- Half done: lint and CI, hooks, the design layer and T2 follow as separate PRs.
- Run first: `python3 tools/verify.py`.
