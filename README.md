# AHA: reader-made hypertext on any page

Highlight words on any web page. AHA shows real quotes that explain them, from
the page itself and from elsewhere, and lets you stretch a quote into its full
section without leaving the page. The plan is in [PLAN.md](PLAN.md).

All four moves are built: **Highlight**, **Stretch**, **Follow** (with Back)
and the **Map**. See "What is verified" below before trusting it.

## Run it

1. Start the local server (needs an Anthropic credential: `ant auth login`, or set `ANTHROPIC_API_KEY`):

   ```bash
   cd server
   uv sync
   uv run python -m aha.server
   ```

2. Load the extension: open `chrome://extensions`, turn on Developer mode,
   click **Load unpacked** and pick the `extension/` folder.

3. Open a page (reload it if it was already open), click the AHA toolbar icon
   to open the side panel, highlight some words, and press **Find** (or Alt+A).

4. On a card: **Stretch** unfolds the section, **Go there** jumps within the
   page, **Follow** opens the other page at the passage. **Back** (top of the
   panel) returns to the words you left. **Map** shows everything so far.

## How it is laid out

| Where | What |
|---|---|
| `extension/content.js` | Reads the page's text, reports the highlight, scrolls to a quote and flashes it |
| `extension/sidepanel.*` | The panel: cards, Stretch, Go there, Follow, Back, links that arrive here |
| `extension/background.js` | Opens a page at an exact passage; remembers where each tab was reached from |
| `extension/map.*` | The map: pages, passages, links; click to jump, shift-click two passages to link them |
| `server/aha/find.py` | Finds the cards: quotes in the page, quotes elsewhere, labelled fallback |
| `server/aha/text.py` | The exact-quote check and the page model |
| `server/aha/llm.py` | The only file that calls Claude (model and effort are set here) |
| `server/aha/web.py` | Fetches any web page and reads it as sections |
| `server/aha/graph.py` | Saved passages and links, in `~/.aha/graph.sqlite` |
| `server/aha/server.py` | The local HTTP server on 127.0.0.1:8765 |

## Rules the code keeps

- A quote is shown only if it is word for word in its source.
- "Elsewhere" is the open web: no site list. Pages are fetched by this server so quotes can be checked against what was actually read. Each card names its site.
- "In this page" and "Elsewhere" are separate groups.
- If no quote exists anywhere, AHA answers in its own words and labels it as unsourced.

## Tests

```bash
cd server
uv run pytest -q                                              # 22 unit tests, no network
uv run --with playwright python ../browser_test/run.py        # the real extension in Chrome
```

Both replace Claude and the web with stand-ins, so they cost nothing.

## What is verified

- **Verified in real Chrome (17 checks):** highlight reaches the panel, quote-first cards, Stretch, Go there, Follow, Back, links that arrive on a page, repainting after reload, the map, jumping from the map, hand-made links.
- **Not verified yet:** any real Claude call (citations, web search), fetching real web pages, the panel docked as Chrome's side panel (the test opens it as a tab), and Alt+A.

## Known limits

- Web search costs per search on top of tokens; each Find makes about three model calls.
- Pages behind logins, paywalls or heavy scripts cannot be fetched as outside sources.
- Chrome does not let extensions read its built-in PDF viewer.
- Each Find sends the page's text to the Claude API.
- Cards arrive per group, not one by one. Speed has not been measured.
