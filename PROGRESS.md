# Progress

Agents add a short entry at the top at the end of every session. Newest first.
Keep each entry to: what changed, what is half done, what to run first.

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
