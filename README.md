# AHA: reader-made hypertext on any page

Highlight words on any web page. AHA shows real quotes that explain them, from
the page itself and from elsewhere, and lets you stretch a quote into its full
section without leaving the page. The plan is in [PLAN.md](PLAN.md).

This is step 1 of 4: **Highlight** and **Stretch**. Follow (with Back) and the
Map come next.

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

## How it is laid out

| Where | What |
|---|---|
| `extension/content.js` | Reads the page's text, reports the highlight, scrolls to a quote and flashes it |
| `extension/sidepanel.*` | The panel: cards, Stretch, Go there, Open |
| `server/aha/find.py` | Finds the cards: quotes in the page, quotes elsewhere, labelled fallback |
| `server/aha/text.py` | The exact-quote check and the page model |
| `server/aha/llm.py` | The only file that calls Claude (model and effort are set here) |
| `server/aha/wiki.py` | Wikipedia search and page text, the first outside source |
| `server/aha/server.py` | The local HTTP server on 127.0.0.1:8765 |

## Rules the code keeps

- A quote is shown only if it is word for word in its source.
- "In this page" and "Elsewhere" are separate groups.
- If no quote exists anywhere, AHA answers in its own words and labels it as unsourced.

## Tests

```bash
cd server && uv run pytest -q
```

The tests replace Claude and Wikipedia with fakes, so they cost nothing.

## Known limits

- Outside sources are Wikipedia only for now.
- Chrome does not let extensions read its built-in PDF viewer.
- Each Find sends the page's text to the Claude API.
