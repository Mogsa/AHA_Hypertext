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

**R1. A selection shows the two buttons.** WHEN the reader selects words on a
web page, a PDF in AHA's reader, or a source in the side panel, THE extension
SHALL show two buttons at the selection, in (push in) and out (pop out), and
SHALL send the selected words, with any formula read whole as TeX, when one is
pressed.

**R2. Quotes are real.** THE server SHALL show a quote only if, after the
same whitespace, quote-mark and TeX normalisation, it is word for word in the
text of the source it names (the reader's page, or a page the server fetched
itself).

**R3. Push in and pop out.** WHEN the reader presses in, THE extension SHALL
show under the selected line a checked quote from the same text, or say that
the text does not explain it. WHEN the reader presses out, it SHALL show a
checked quote from outside sources. One answer is shown at a time, the quote
first and then one line saying where it is from, and the first answer within
2.5 s.

**R4. Two directions.** THE answers to in SHALL come only from the text being
read, and the answers to out only from other sources; each out answer SHALL
name its site, and say so when the page's author cited it.

**R5. Stretch.** WHEN the reader presses the same button again, or Stretch,
THE answer SHALL widen one level in place, from the quote to its paragraph to
its section, with the quote marked; Fold SHALL narrow it one level.

**R6. Follow and Back.** WHEN the reader presses Go there on an in answer,
THE extension SHALL scroll to the passage and flash it. WHEN the reader presses
Follow on an out answer, THE side panel SHALL open the source as AHA read it,
at the quote, and save a two-way link; each further Follow SHALL add a step to
a breadcrumb, and Back or the breadcrumb SHALL return to any earlier step, its
first entry to the words the reader left. Open original SHALL open the real
page at the quote.

**R7. Labelled fallback.** IF no checked quote exists outside the text, THEN
THE answer to out SHALL be labelled as AHA's own words and SHALL NOT be styled
as a quote. Push in has no fallback: "not in this text" is its answer.

**R8. Saved passages re-anchor.** WHEN a page with saved passages is loaded
again, THE extension SHALL underline each saved passage at the place the
reader marked it, including passages with formulas and in PDFs.

**R9. Map.** WHILE the map is open (only when the reader asks for it), THE map
SHALL show every page that has a mark or a followed link, the links between
passages, jump to a passage when it is clicked, and draw a hand-made link
between two shift-clicked passages.

**R10. The explains-check.** IF the checking model says a quote does not
explain the highlight, THEN THE server SHALL drop it; IF it says the quote
only half explains, THEN THE card SHALL say so; IF the check fails to run,
THEN THE server SHALL drop nothing.

**R11. PDFs.** WHEN the tab is a PDF, THE panel SHALL offer arXiv's web
version when there is one and otherwise AHA's own reader, where R1 to R9
hold as on a web page.

**R12. A typed question.** WHEN the reader presses Ask on an answer and types
a question or a guess, THE extension SHALL send it with the same direction and
show the new answer in the same place. There is no quick answer in AHA's own
words by default and no Google box.

## Out of scope

Anything here needs Morgan's yes before any code is written.

- Chat, conversations, threads or "side chats". One question gives one set of cards.
- A public link server, accounts, sync, sharing, micropayments, or social features.
- A copy of Xanadu. AHA adds to the pages as they are.
- A site allowlist that blocks sources. Sources are ranked and labelled, never blocked.
- Checking AI-written answers on AI chat pages ("receipts for AI text"), for now.
- Browser alert, confirm or prompt dialogs. Messages go in the panel.
- New extension permissions or host permissions.
