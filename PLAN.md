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
2. **Follow** (built): open the source at the passage, save the two-way link, Back bar, repaint saved passages on return.
3. **The map** (built): pages, passages and links; click to jump; shift-click two passages to link them.
4. **Make it quick** (not started): cards appearing one by one, first card within about 2.5 seconds.

Built means it passes the browser test with stand-ins. Nothing has run against the real Claude API or the real web yet.

Later, only if the toy earns it: sharing a trail as a small verifiable file; pages that react to what is already in the map.

## Assumptions

1. A real quote with a one-line pointer helps more than a generated explanation.
2. A page often explains its own words somewhere else in its text.
3. Web search finds pages good enough to quote. There is no site list, so each card names its site and the reader judges.
4. Most pages can be fetched and read as text. Paywalled and script-heavy pages fail.
5. Exact-match checking stops invented quotes. It does not stop a real quote that misses the point.
6. Four moves are enough, with no chat.
7. Sending each page's text to the Claude API is acceptable.

## Open choices

- The map records pages with a highlight or a followed link, not the whole browser history.
- Whether to use AHA on pages behind a login (their text is sent to the model).
- A typed question without a highlight, and PDFs, are not built.
