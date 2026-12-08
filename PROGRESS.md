# Progress

Agents add a short entry at the top at the end of every session. Newest first.
Keep each entry to: what changed, what is half done, what to run first.

## 2026-12-08: rules files

- Changed: added CLAUDE.md, SPEC.md (R1 to R12, out of scope), features.json
  (each requirement tied to its existing T0, T1 and T2 checks) and
  `tools/verify.py`, which runs the checks and is the only writer of `passes`.
- State: T0 45 of 45 and T1 51 of 51 pass. R4, R5, R7, R10, R11 and R12 pass.
  R1, R2, R3, R6, R8 and R9 wait on a T2 run on Morgan's Mac. R3's speed
  check ("the first card arrives within 2.5 s") is not in walk.py yet.
- Half done: lint and CI, hooks, the design layer and T2 follow as separate PRs.
- Run first: `python3 tools/verify.py`.
