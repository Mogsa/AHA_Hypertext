# Progress

Agents add a short entry at the top at the end of every session. Newest first.
Keep each entry to: what changed, what is half done, what to run first.

## 2026-12-10: the in/out design (extension 0.8.0)

- Changed: select words and two chips appear, **in** (teal) and **out** (amber)
  (`extension/pop.js`, `pop.css`, shadow root, attached by content.js, the PDF
  reader and the side panel). The answer opens under the line: one quote, one
  source line. Pressing again or Stretch zooms quote, paragraph, section; Fold
  goes back. Push in can say "Not in this text". Ask (hidden until pressed) sends
  a question or guess with the same direction. Follow opens the source in the
  side panel as a reader view at the quote (`/api/read`); steps stack as a
  breadcrumb with ← and Open original. With nothing followed, the panel shows
  "You came here from ..." lines. Server: `direction` "in" | "out" on
  /api/find (in: page only, no fallback; out: outside only, labelled fallback;
  no quick answer or Google card either way). Removed from the UI: Find, the
  question box, the card carousel, the mode toggle, the Google box.
  New test: `server/tests/test_inout.py`.
- Ported with Morgan's yes (10 Dec, decision card): `browser_test/run.py` now
  drives the chips (63 checks), `visual.py` shoots the answer under the line on
  `pages/article.html` and the panel start and reader view, `walk.py` presses
  in then out per hop and continues through Open original. SPEC R1, R3 to R7,
  R9, R11, R12 and features.json reworded for the new flow. Old panel baselines
  are now unused; the new shots are NEW until Morgan accepts them. DESIGN.md
  rules 1 and 4 still describe the old panel (Morgan owns that file).
- Not verified: real Claude, real pages, the docked side panel opening on
  Follow (chrome.sidePanel.open from a page click; the test opens the panel as
  a tab), Alt+A.
- Run first: `python3 tools/verify.py`; on the Mac, the T2 walk (walk.py) live.

## 2026-12-10: the hybrid Find

- Changed: the page is read first as a word-filtered slice (`excerpt.slice_around`:
  sentences sharing a word with the highlight or question, one either side, rarest
  words first), the whole page only if the slice gives no card. Outside: named
  sources and one web search now run side by side by default (`AHA_SEARCH=fallback`
  restores search-only-when-needed); Claude's search is driven by Haiku
  (`AHA_SEARCH_MODEL`, falls back to Sonnet on an API error); Haiku points at up
  to 8 places, then `llm.pick` (Sonnet, `AHA_PICK_MODEL`, "off" to skip) keeps the
  best 3 and rewrites their notes; the Haiku explains-check still runs after.
  New tests: `tests/test_hybrid.py`.
- Not verified: real Claude. Whether Haiku 5.5 accepts web_search_20260318 is
  untested; if not, the fallback to Sonnet keeps search working at the old price.
- Run first: the bench on the Mac against the earlier runs in ~/aha-bench/runs.

## 2026-12-08: cutting the cost of a Find

- Changed: `known.py` (model names sources from memory, resolved to real
  addresses; web search only when fewer than 2 known pages, or when they give no
  quote), `excerpt.py` (outside pages sent as their best-matching passages, about
  3,000 tokens each; quotes still checked against the whole page), `cache.py`
  (local store of fetched pages and finished cards; the server opens it, tests
  never do; off in record/replay and with AHA_CACHE=off), `llm.cite` (Haiku 5.5
  first, Sonnet once if Haiku cites nothing; documents marked for prompt
  caching), `tests/conftest.py` (no test reaches Claude to name sources).
  `browser_test/bench.py` compares two versions on the same highlights through
  a token-counting proxy (smoke-tested against a fake Claude API).
- Not verified: no real Claude run. Cost and quality change unmeasured; the
  plan's estimate is about 1 to 2 cents per Find on a paper.
- Run first: the bench on the Mac (top of `browser_test/bench.py`), then
  `judge.py` on its report.

## 2026-12-08: T2 on the Mac, cost log

- Changed: `server/aha/usage.py` (one JSON line per Claude call with an
  estimated cost; `AHA_DAILY_USD` ceiling), `server/aha/replay.py`
  (record/replay of Claude, pages and search engines), `llm.py` routes every
  call through `_send`. `walk.py` now times the first card, logs cost per Find
  and saves the cards. New: `journey.py`, `journeys/lejepa.json` (7 journeys,
  about 10 Finds, one prompt-injection page), `judge.py`, docs/T2-on-mac.md.
- Not verified: no live run yet (the cloud cannot reach arXiv). Record mode,
  replay and the judge were tested only with stand-ins.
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

## Design pass on the in/out UI (10 Dec, PR 8)
- Compared light and dark shots with Gwern popups, Wikipedia page previews and Matuschak's stacked notes (references and side-by-sides in project files aha/design-review/).
- Chips are now one segmented pill (dot + in / out), starting at the end of the selection; beside the line when there is no room above.
- The answer lines up with the reading column, reads at the page's own font size, has a quiet head line (direction, source, pager, close), the quote as hero, then one filled action and quiet Stretch/Fold/Ask. Loading shows skeleton lines.
- Side panel: home shows a small picture of the two buttons and one sentence; came-from lines are list rows; "Open original ↗" is quieter.
- Not changed: the answer still floats over the text below (like Wikipedia previews) rather than pushing it down; in-flow pop-ins were judged too risky on other people's DOM and would break the under-the-line check.
- New screenshot shots are NEW (no baselines); map-light/dark DIFF from the earlier port. Morgan accepts baselines.
