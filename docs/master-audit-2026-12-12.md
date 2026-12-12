# AHA Master Audit & Simplification Brief (2026-12-12)

> Written for Morgan and for any cloud or local agent picking up AHA. Every metric below was verified directly against raw Claude Code transcripts (155 pure Morgan prompts, Nov 24–Dec 10), the Dec 7 Antigravity session, `AHA_Hypertext` (`claude/project-thread-1tdpgl`), `AHA_T2/server/runs/live-1/`, `~/.aha/graph.sqlite`, `~/.aha/ledger.jsonl`, `~/.aha/usage.jsonl`, and `~/.aha/runs/`.

---

## 1. Morgan's Real Intent (North Star)

When I'm reading anything on the web — a paper, Wikipedia, an article, or an AI chat — I want to highlight words I'm stuck on (or type a quick intuition) and immediately see the **real quotes** that explain them, from this page (`in`) or outside (`out`), without walls of generated AI text. Clicking should widen the quote in place (stretch) or follow it into the source and come right back, quietly keeping my trail. The whole system must stay small enough that I actually understand what it's doing, fast, cheap, and **proven** to work on real pages instead of buried under unmerged branches and process machinery.

---

## 2. Ground-Truth State Across All Repos & Logs (PROVEN on 2026-12-12)

### Repo & Branch Fragmentation
- **5 separate folders** exist on Desktop: `aha-probe`, `aha` (10,182 lines, frozen Dec 1, `stuck_points.md` empty), `aha-wt` (13 prunable worktrees), `AHA_Hypertext` (active repo + 2 nested `.claude/worktrees/`), and `AHA_T2` (detached HEAD duplicate).
- **`origin/main` in `Mogsa/AHA_Hypertext` has NONE of the Dec 8–10 work merged.** Four branches diverged without landing:
  - `origin/claude/project-thread-1tdpgl`: +22 commits ahead of `main` (v0.8.0 inline `in`/`out` chips UI; local `AHA_Hypertext` is 3 commits behind `origin`).
  - `claude/core-idea-improvements-ff5d14`: +36 commits ahead, 1 behind `main` (memory-first source recall; cut cost `8.7x` from `$0.332` to `$0.038`/Find).
  - `claude/agent-techniques-codebase-d1176c`: +14 commits ahead of `main` (fixes the whole-word `contains_quote` bug and arXiv title bug — **unmerged**, so `1tdpgl` still ships the substring bug).
  - `origin/claude/project-thread-byij7u`: +12 commits ahead of `main` (Hybrid Find).

### Real Codebase Size (`AHA_Hypertext` on `1tdpgl`)
- Production code: `server/aha/` = **2,188 lines** Python (324 branches across 13 files) + `extension/` = **1,432 lines** JS + **287 lines** CSS = **3,907 lines**.
- Test, harness & governance overhead: `server/tests/` + `browser_test/` + `tools/` + `.claude/hooks/` = **3,567 lines**, plus 3 reviewer agent prompts, 2 CI workflows, 29+ PNG baselines, Ruff, Pyright, Biome, Stylelint, axe-core, and bundled PDF.js WASM.

### Proven Live-Run Results (Real Claude on Real Web Pages)
- **Unit & static checks (T0):** `106 passed in 5.40s`, Ruff + Pyright `0 errors` — all on stand-ins with no network or real Claude.
- **Live walk (`AHA_T2/server/runs/live-1/report.md` & `judge.json`):**
  - **10 of 43 checks FAILED** across 6 Finds; total cost `$1.199` (**`$0.20`/Find**).
  - **3 of 6 Finds returned ZERO checked quotes** (`collapse`, `stop-gradient`, `probes`).
  - **5 of 6 Finds missed the 2.5 s first-card limit** (`3.0 s`, `8.6 s`, `12.9 s`, `4.9 s`, `3.5 s`; only `probes` hit `2.1 s`, with 0 quotes).
  - **Opus 5.5 relevance judge (`live-1/judge.json`):** only **5 of 11 live cards passed (45%)**. Failures included a Wikipedia infobox dump, a half-formula fragment (`}\n\nHere the covariance matrix is Σ = AA^T`), and tangential mentions.
- **Cost-optimization benchmark progression (`~/.aha/runs/2026-12-08_*.jsonl`, 8 highlights):**
  - `a397cd0`: median first card `5.28 s`, total `11.86 s`, avg `$0.332`/Find.
  - `3a39042`: median first card `3.05 s`, total `10.94 s`, avg `$0.038`/Find (0 zero-card cases on those 8).
- **Total API spend logged:** `$11.143` across 643 settled calls (`~/.aha/ledger.jsonl`) + `$0.383` across 43 calls (`~/.aha/usage.jsonl`) = **`$11.53`** split across two disconnected ledgers.
- **Real human usage (`~/.aha/graph.sqlite`):** **7 real highlights across 4 pages** (`Superfluidity`, `Mount Vernon`, `I-JEPA arXiv`, `Louis Slotin`), 14 edges. Anchor `#9` on Mount Vernon literally saved `"Skip to main content\n\nBuy Tickets\n\nQuick Links\n\nActivities..."` as a verified quote.

---

## 3. Concrete Bugs & Architectural Slop Found in `AHA_Hypertext`

1. **4 serial LLM calls on `pop out`, with a weaker model second-guessing a stronger model (`server/aha/find.py` + `llm.py`):**
   `name_sources` (Sonnet) + `search_web` (Haiku) -> `cite` (Haiku, fallback Sonnet) -> `pick` (Sonnet picks top 3 from up to 8 quotes) -> `judge` (**Haiku — weaker than Sonnet!** — immediately re-grades the 3 quotes Sonnet just picked). Cut `judge` on the live path or fold it into `pick`.
2. **Dead legacy code still sitting inside `find.py` (~100 lines):**
   `quick_answer()`, `google_answer()`, `sources.google()`, `Card.extra`, `mode="paper"|"web"`, and the legacy `direction=""` 4-thread executor remain in `find.py` even though `SPEC.md` R12 and `PROGRESS.md` explicitly removed quick answers, Google cards, and mode toggles from the UI. `DESIGN.md` rule 8 also still references the deleted Google box.
3. **Whole-word quote check bug still unmerged (`server/aha/text.py:43`):**
   `contains_quote` on `1tdpgl` is still `q in normalise(source)` with no word boundaries and no minimum length (`"he cat"` matches `"the cat sat"`). The fix (`9336ef9`) is stranded on `agent-techniques-codebase-d1176c`.
4. **Navigation/boilerplate garbage passes quote verification (`graph.sqlite` Anchor #9):**
   `web.py` lets header/nav text (`Skip to main content / Buy Tickets / Quick Links`) survive extraction and get cited as a "real quote."
5. **`features.json` green-washes reality:**
   Reports `10 of 12` requirements passing while live relevance is `45%`, half of live LeJEPA Finds return 0 quotes, and Morgan has only used it on 4 real pages total.
6. **Two disconnected cost ledgers (`ledger.jsonl` vs `usage.jsonl`)** and `usage.py` lacks a file lock.

---

## 4. Top 5 Big-Picture Questions to Resolve

1. **Are we building a reading tool Morgan actually uses every week, or an AI-agent software-engineering sandbox?** Over 55% of the repo is governance/testing infrastructure (`3,567` lines of tests/hooks/harnesses + 4 diverged branches) while live quote relevance is `45%` and Morgan literally told Claude *"i don't understand what you are doing exactly ngl"* (Dec 8).
2. **Why is `pop out` still 4 sequential LLM calls + 5 web fetches (`10–13 s`) when 1 fast path covers 80% of lookups?**
3. **Why maintain 5 repos and 4 unmerged branches instead of ONE clean `main`?**
4. **Why does `AHA_Hypertext` have PDF.js WASM, a full Map view, hand-drawn shift-click links, and 29 visual baselines before `in` and `out` work reliably on 10 real web pages?**
5. **What proves AHA beats a 1-line terse prompt in Claude/NotebookLM?** (Never tested head-to-head on 10 real lookups yet.)

---

## 5. Simplification Target (Before -> After)

| Area | Before (`AHA_Hypertext` `1tdpgl` + siblings) | After (Clean Single-Main Slice) |
|---|---|---|
| Active repos & diverged branches | 5 folders, 4 unmerged branches (+12 to +36 commits each) | **1 repo (`AHA_Hypertext`), 1 `main` branch** (archive `aha`, `aha-probe`, `AHA_T2`, `aha-wt`) |
| `server/aha/` Python code | 2,188 lines, 13 files, 324 branches | **~850–1,000 lines, 6–7 files, ~130 branches** (delete dead Google/quick-answer/mode/`direction=""` paths, merge `pick` + `judge`, unify `usage`/`ledger`, drop premature `cache.py` & `replay.py` complexity until core works) |
| `pop out` LLM call chain | Up to 4–5 LLM calls (`name` + `search` -> `cite` -> `pick` -> `judge`) | **2 calls max** (1 fast source pick/search -> 1 Sonnet `cite` with quality + 1-line note; no Haiku second-guessing Sonnet) |
| `extension/` JS + CSS | 1,719 lines + bundled PDF.js WASM + Map + Reader | **~700–850 lines** (focus strictly on `in`/`out` chips + under-the-line quote/stretch + Follow/Back side panel; park Map & PDF reader until core hits >=80% live pass rate) |
| Tests & governance overhead | 3,567 lines + 5 hooks + 3 agent files + 29 baselines | **~600 lines**: 1 fast unit suite (including whole-word quote + nav-strip lie detectors) + 1 real-page 10-case live eval that prints actual quotes & timing |

---

## 6. Rules for Any Agent Reading This File
- **Read raw outputs, never trust `features.json` green checkmarks.** Always inspect actual quotes returned on real pages (`live-1/judge.json` showed 45% real pass while `features.json` showed 10/12 passing).
- **Do not add another branch, abstraction, cache, hook, or test harness** until one small slice (`highlight -> in/out -> verified quote that actually explains in <= 3s`) works cleanly on 10 real web pages on a single `main` branch.
- **Ask Morgan before merging/deleting repos or branches or changing `SPEC.md` / `DESIGN.md`.**
