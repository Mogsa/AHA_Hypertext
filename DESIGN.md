# AHA design rules

Short rules, each with the check that enforces it where one exists. Morgan owns
this file. The panel should feel like a calm reading margin, not an app.

## Rules

1. **Two buttons, one answer, under the line.** Selecting words shows one small
   pill at the end of the selection: **in** (push in: where this text explains
   it) and **out** (pop out: what other sources say). The answer opens just under
   the line, lined up with the reading column, at the page's own text size: a
   quiet line saying where it is from, one quote, then one filled action (Go
   there, Follow or Look outside) and quiet Stretch, Fold and Ask. More answers
   wait behind the pager. The side panel holds only the trail and the source
   being read. Checks: T1 "selecting words shows two chips, in and out", "one
   quote and one source line", "the answer opens under the line, not in a
   panel"; baselines.
2. **The quote is the largest text on a card**, in the serif face. The model's
   line sits under it, smaller and grey. Check: T1 "the quote comes before the
   model's line"; baselines.
3. **At most two type sizes on a card:** 14/20 (or 15/23 for the quote) for
   reading, 12/16 for labels.
4. **Two direction colours, and only for direction**: teal means in (this text),
   amber means out (other sources) and also the reader's own marks and
   partial-fit notes. They appear as a small dot and label, a pressed-chip wash
   and the marked words in a stretched passage, never as filled panels or
   borders. Everything else is grey on the surface. Red only for errors.
   Check: Stylelint refuses raw colours outside `extension/tokens.css`.
5. **Every colour and font comes from `extension/tokens.css`.** A new colour is a
   new token, which review sees. Check: Stylelint (`color-no-hex`,
   `color-named`, `function-disallowed-list`, font families).
6. **One spacing scale: 4, 8, 12, 16, 24 px.** Older off-scale values (6, 10,
   14 px) remain in the CSS; do not add new ones.
7. **Nothing moves unless the reader asked.** No auto-scrolling the panel, no
   animation beyond a 150 ms fade, and none with reduced motion. The skeleton
   appears only after 300 ms of waiting.
8. **Unchecked text never looks like a quote.** AHA's own words are labelled and
   set in the sans face; Google's answer sits in its own folded box.
   Check: T1 "the quick answer comes first and is labelled as AHA's own words".
9. **Contrast at least 4.5:1** for text. Check: axe-core in `browser_test/visual.py`
   fails on serious or critical findings.
10. **No browser dialogs.** Messages go in the panel's status line.

## Checks

- `browser_test/visual.py` shoots every panel state (empty, loading, cards,
  stretched, unsourced, error) at 360 and 480 px in light and dark, the map
  (empty and with passages) in light and dark, and the PDF reader, then
  compares each with `browser_test/baselines/<machine>/`. It also runs axe-core
  on the panel and the map.
- A changed shot is a design decision. The PR shows before and after, and only
  Morgan accepts new baselines (`AHA_UNLOCK=1 ... visual.py --accept`). Agents
  cannot write to `browser_test/baselines/`.
- Baselines are per machine (fonts differ): `linux` for cloud agents, `darwin`
  for Morgan's Mac, `ci` for GitHub Actions. CI's own come from the "Accept
  screenshot baselines" workflow, which Morgan runs by hand; it pushes them to a
  branch for him to merge. Until `ci` exists, CI reports its shots as NEW
  without failing, and still fails on any accessibility finding.
- The `design-reviewer` agent (`.claude/agents/design-reviewer.md`) compares
  before and after against these rules and comments; it never approves.

## Reference shots

`docs/design-examples/earlier-panel.png` is the panel before the calmer
redesign that followed Morgan's "the UI feels chunky": a filled amber button,
capitals in the header, a ruled stretch box. `docs/design-examples/calmer-panel.png`
is the current direction: surfaces on a warm grey, one dark button, amber only
for the reader's marks. Prefer changes that move further in that direction.
