# Progress

Agents add a short entry at the top at the end of every session. Newest first.
Keep each entry to: what changed, what is half done, what to run first.

## 2026-12-08: rules kept by tools instead of by reading

- Changed: four new T0 files that turn rules from CLAUDE.md into checks:
  `test_text_properties.py` (Hypothesis on the word-for-word check),
  `test_card_rules.py`, `test_contract.py` (extension and server agree) and
  `test_boundaries.py` (import layers, one Claude caller, no dead code).
  `text.checked_quote` returns a `CheckedQuote`; `Card.quote` accepts nothing
  else, so Pyright rejects a card whose quote skipped the check. `Card` refuses
  an unknown group, a quote card with no quote and an own-words card with one.
  `find.find` raises `RuleBroken` on a page quote that is not on the page.
  `server.do_POST` is split in three. The extension's JS is type-checked
  (`npm run typecheck`, `jsconfig.json`, type comments only).
- Behaviour that changed: a stored page quote the page no longer says is left
  out of what the store serves; only when no stored quote is left is a fresh
  Find paid for. Before, the stale quote was shown.
- The quote check now wants whole words (Morgan said yes): "he cat" is no
  longer found in "the cat sat". A word is a run of letters or a run of
  digits, so a footnote number glued to a word ("result1") does not hide it.
  Scripts with no spaces between words (`_UNSPACED_SCRIPTS` in `text.py`) are
  left as they were. Finding where a highlight sits (`section_containing`) is
  unchanged. Tests: `test_quote_whole_words.py`. Not measured: how many real
  cards this drops. Known to be dropped now: a quote ending where the page
  glued two words together ("Read moreAbout us"), a quote cut mid-word by
  `excerpt.pick`'s budget, and a Korean stem without its particle.
  The old expected-failure test for this in `test_text_properties.py` now
  passes; its mark is Morgan's to remove (the file is locked).
- Found, not fixed (pinned as an expected failure in the same file): a soft
  hyphen between a letter and its accent hides the word.
- Half done: `find._outside_pages_searched` is still 90 lines; left alone
  because find.py is being changed on another branch (see `ruff.toml`). No CI
  job runs the JS type check (the workflow is locked). Mutation testing was a
  one-off on `text.py` against three test files: 104 of 122 caught, none of
  the 18 survivors in `normalise`, `contains_quote` or `checked_quote`.
- Not verified: no real Claude run (T2). An independent review planted eight
  breaks; all are caught now, two of them only after its findings were fixed.
- Run first: `python3 tools/verify.py`, then `npm ci && npm run typecheck`.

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
