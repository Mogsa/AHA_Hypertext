# AHA spec

Owner: Morgan. Agents may propose changes in a PR, but never edit this file as
part of a feature task. The plan and the reasons behind it are in
[PLAN.md](PLAN.md); this file says only what AHA must do.

AHA is reading augmentation in Chrome. A reader highlights words on any page;
AHA finds the thread through what interests the reader and shows real quotes
that explain them, checked word for word. It only adds to Chrome.

Each requirement is written in EARS form ("WHEN ... THE ... SHALL", "IF ...
THEN ..."). Each has one acceptance check: the tests listed for it in
[features.json](features.json). `tools/verify.py` runs those tests and is the
only thing that sets `passes` there.

Tiers: **T0** unit tests (`server/tests`), **T1** the real extension in Chrome
with stand-ins (`browser_test/run.py`), **T2** real Claude on real pages
(`browser_test/walk.py`, on Morgan's Mac).

## Requirements

**R1. Highlight reaches the panel.** WHEN the reader selects words on a web
page, a PDF in AHA's reader, or a formula, THE panel SHALL show the selected
words, with any formula read whole as TeX.

**R2. Quotes are real.** THE server SHALL show a quote only if, after the
same whitespace, quote-mark and TeX normalisation, it is word for word in the
text of the source it names (the reader's page, or a page the server fetched
itself).

**R3. Find.** WHEN the reader highlights words or types a question and
presses Find (or Alt+A), THE panel SHALL show at least one card, one card at a
time, with the checked quote before the model's one-line pointer, and the
first card within 2.5 s.

**R4. Two groups.** THE panel SHALL keep cards from "In this page" and from
"Elsewhere" as separate, labelled groups, and each Elsewhere card SHALL name
its site and the kind of source it is.

**R5. Stretch.** WHEN the reader presses Stretch on a card, THE card SHALL
unfold the full section around the quote, with the quote marked, in place.

**R6. Follow and Back.** WHEN the reader presses Follow, THE extension SHALL
open the source at the passage and flash it, save a two-way link, list that
link on the far page, and offer Back to the words the reader left.

**R7. Labelled fallback.** IF no checked quote exists anywhere, THEN THE card
SHALL be labelled as AHA's own words and SHALL NOT be styled as a quote.

**R8. Saved passages re-anchor.** WHEN a page with saved passages is loaded
again, THE extension SHALL underline each saved passage at the place the
reader marked it, including passages with formulas and in PDFs.

**R9. Map.** WHILE the map is open, THE map SHALL show every page that has a
highlight or a followed link, the links between passages, jump to a passage
when it is clicked, and draw a hand-made link between two shift-clicked
passages.

**R10. The explains-check.** IF the checking model says a quote does not
explain the highlight, THEN THE server SHALL drop it; IF it says the quote
only half explains, THEN THE card SHALL say so; IF the check fails to run,
THEN THE server SHALL drop nothing.

**R11. PDFs.** WHEN the tab is a PDF, THE panel SHALL offer arXiv's web
version when there is one and otherwise AHA's own reader, where R1 to R9
hold as on a web page.

**R12. A typed question.** WHEN the reader types a question, THE panel SHALL
show a quick answer labelled as AHA's own words first, then checked quotes,
and SHALL show any Google answer only in its own box, never fetched, ranked or
saved.

## Out of scope

Anything here needs Morgan's yes before any code is written.

- Chat, conversations, threads or "side chats". One question gives one set of cards.
- A public link server, accounts, sync, sharing, micropayments, or social features.
- A copy of Xanadu. AHA adds to the pages as they are.
- A site allowlist that blocks sources. Sources are ranked and labelled, never blocked.
- Checking AI-written answers on AI chat pages ("receipts for AI text"), for now.
- Browser alert, confirm or prompt dialogs. Messages go in the panel.
- New extension permissions or host permissions.
