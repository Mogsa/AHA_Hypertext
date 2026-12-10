# UI ideas taken from other tools (10 Dec 2026)

Each idea names its source and what it becomes in AHA. Built ones are on the
branch `claude/project-thread-dxcunh`; the rest are proposals. Pictures (the
reference, AHA today, AHA with the idea) are in the project files under
`aha/steal/`; `browser_test/steal.py` makes the AHA shots.

## Built

1. **Mark the asked words, and point at them.** Source: Apple's Look Up (the
   word turns yellow and the popover has a notch aimed at it), Wikipedia's page
   previews (the tail). In AHA: once in or out is pressed, the blue selection
   becomes a teal (in) or amber (out) wash with an underline, using the CSS
   Custom Highlight API so the page's DOM is untouched, and the answer has a
   small notch aimed at the asked words.
2. **The pill moves into the answer.** Source: Apple's Look Up, whose
   Dictionary / Wikipedia switch sits inside the popover. In AHA: when the answer
   opens, the same in/out pill moves into the answer's first line and replaces
   the "In this text" / "Out" label (the words remain for screen readers). One
   object on the page instead of a pill above the line and a box below it.
3. **The rail.** Sources: ScholarPhi's usage count and "declutter", the ticks
   Chrome's find bar puts in the scrollbar, Hypothesis's bucket bar. In AHA:
   while a push-in answer is open, a thin rail at the window's right edge shows
   every place this text explains the words (teal ticks, the one shown is
   longer, click one to show it), where the reader asked (a grey ring), and the
   reader's saved marks (amber).
4. **Single keys.** Source: Linear and Superhuman. In AHA: I and O ask, Enter
   does the filled action (shown as ↵ on the button), S stretches, F folds, the
   arrow keys page, Escape closes. Never while typing in a field.

## Proposed, not built

5. **Make room instead of covering** (VS Code's Peek, which opens inside the
   editor and pushes the lines below down). Needs a spacer in the page's DOM;
   risky on pages run by React. Try after the rail.
6. **Breadcrumbs with a menu per step** (VS Code's breadcrumbs). Each step of
   the side panel's trail opens a list of the other links followed from there.
7. **One ladder: peek, side, full** (Notion's center peek, side peek, full
   page). Answer under the line, then the side panel, then the real tab, each
   with the same expand icon, and up/down arrows in the panel header to step
   through the trail.
8. **Margin mode on wide windows** (Tufte CSS sidenotes). The answer sits in the
   right margin beside its line, covering nothing.
9. **Answers inside answers** (Gwern's recursive popups, Matuschak's stacked
   notes). Selecting words inside an answer shows the pill again.
10. **Show where it is reading while it waits** (Perplexity lists its sources
    first). The waiting state names the pages being read, with their icons.
