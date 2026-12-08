# AHA plan: hypertext revived in the browser

The living version of this plan is a doc: https://claude.ai/artifact/8zEruhNcdgo4d3Cpy3y1yt

## The idea

AHA is a small browser extension that gives any web page the hypertext the web
left out: links made by the reader, between passages, that open in place and
run both ways. Bush's Memex (1945) had reader-built trails. Nelson proposed
stretchtext and two-way links between passages. Brown's HES, FRESS and
Intermedia built working versions. The 1989 web kept only a one-way,
author-chosen link to a whole page. A model can now compute the rest when a
reader asks, on pages as they are.

## The four moves

1. **Highlight.** Select words on any page. AHA shows where this page explains them and where another source does, as real quotes.
2. **Stretch.** Open a quote into its full section, in place.
3. **Follow.** Go to the source at the exact passage. The link is remembered both ways, and Back returns to the words you left.
4. **Map.** Toggle one page showing every page you have been through and everything you highlighted; click any of it to go back.

If a feature is not one of these four moves, it is not in AHA. No chat, no threads, no modes.

## Three rules

1. AHA points and never replaces. A machine-checked quote comes first; the model adds one line. The only exception is a labelled fallback when no quote exists.
2. "In this page" and "Elsewhere" stay separate.
3. Everything saves itself. No pin button, nothing to organise.

## Build steps

One test throughout: start on the LeJEPA paper and navigate outward across the web.

1. **Highlight on any page** (built): extension, side panel, quote-first cards in two groups, Go there, Stretch.
2. **Follow**: open the source at the passage, save the two-way link, Back bar, repaint highlights on return.
3. **The map**: the toggle page, click to jump, draw a link by hand.
4. **Make it quick**: cards appearing one by one, first card within about 2.5 seconds.

Later, only if the toy earns it: sharing a trail as a small verifiable file; pages that react to what is already in the map.

## Open choices

- The map records pages with a highlight or a followed link, not the whole browser history.
- Outside sources start as Wikipedia only; which hosts to add is undecided.
- Whether to use AHA on pages behind a login (their text is sent to the model).
