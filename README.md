# AHA: reader-made hypertext on any page

Select words on any web page and two small buttons appear: **in** and **out**.
**in** (push in) finds where the text itself explains them, or says honestly
that it does not. **out** (pop out) finds real quotes from other sources. The
answer opens under the line: one quote, checked word for word, and one line
saying where it is from. The plan is in [PLAN.md](PLAN.md); the design is in
"What AHA is for" (https://claude.ai/artifact/EVnAhW4JBxgZkhovBRX2tt).

## Run it

1. Start the local server (needs an Anthropic credential: `ant auth login`, or set `ANTHROPIC_API_KEY`):

   ```bash
   cd server
   uv sync
   uv run python -m aha.server
   ```

2. Load the extension: open `chrome://extensions`, turn on Developer mode,
   click **Load unpacked** and pick the `extension/` folder.

3. Open a page (reload it if it was already open) and select some words. Press
   **in** or **out** (or Alt+A, then Enter, from the keyboard).

4. On an answer: press the same button again (or **Stretch**) to zoom out from
   the quote to its paragraph, then its section; **Fold** goes back a level.
   **Go there** jumps to an answer in this text. **Follow** opens an outside
   source in Chrome's side panel, as AHA read it, at the quote. Select words
   there and press in or out again to keep going; each step stacks in the
   breadcrumb at the top of the panel, and **←** or the first entry goes back.
   **Open original** turns the source into a real tab. **Ask** types a
   question or a guess for the same button. **Map** (foot of the panel) shows
   everything so far.

## How it is laid out

| Where | What |
|---|---|
| `extension/pop.js`, `pop.css` | The in and out buttons at a selection, and the answer under the line (in a shadow root) |
| `extension/content.js` | Reads the page's text and the highlight, scrolls to a quote and flashes it, attaches pop.js |
| `extension/sidepanel.*` | The trail: each followed source as a reader view at the quote, the breadcrumb and Back; with nothing followed, where you came to this page from |
| `extension/background.js` | Streams answers from the server, keeps the trail, opens a page at an exact passage |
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
uv run pytest -q                                              # 106 unit tests, no network
uv run --with playwright python ../browser_test/inout.py      # 37 checks of in/out, the popup and the side-panel trail in Chrome
uv run --with playwright python ../browser_test/run.py        # the older panel's checks (see PROGRESS.md: they test the removed Find panel)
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

## PDFs

Chrome's built-in PDF viewer gives an extension no text, so AHA cannot work inside it.
When the tab is a PDF the panel says so and offers one button:

- For an arXiv PDF it opens arXiv's web-page version of the paper (`arxiv.org/html/<id>`, then ar5iv) when there is one.
- For any other PDF, or an arXiv paper with no web version, it opens the PDF in AHA's own reader
  (`extension/reader.html`, built on the bundled pdf.js in `extension/pdfjs/`). Highlight, Find, Go there,
  Follow, saved passages and the map work there as on a web page. Passages are saved under the PDF's own address.

Following a card that points at a PDF opens it in the reader directly. The server reads PDFs it finds on the
web with `pypdf`, one section per page, and prefers the arXiv web version for arXiv PDFs.

Known limits: PDFs on your disk (`file://`) are not supported yet; scanned PDFs with no text cannot be read;
words broken by a hyphen at a line end stay broken in quotes.

## Why a card can be trusted, and where it cannot

1. **The words are real.** Every quote is checked word for word against the page the server itself fetched
   (or the page you are on). A quote that is not there is never shown.
2. **The author's own sources come first.** Links and reference-list entries in the paragraph you highlighted in
   are sent along; the server reads those pages before searching. Such a card says "cited by this page".
3. **Every outside card says what kind of source it is** (paper, encyclopedia, university page, documentation,
   question and answer site, web page), and better kinds are shown first. Nothing is blocked.
4. **A second, small model checks that the quote explains the highlight** (`AHA_JUDGE_MODEL`, default
   `claude-haiku-5-5`; set it to `off` to skip). Quotes that do not explain are dropped; quotes that only half
   explain are marked "Related, but may not explain it." If the check fails to run, nothing is dropped and the
   server prints a line saying so.

What this does not do: it does not tell you the source is right, only what it is and that the words are its own.
Citations inside a PDF ("[12]") are not followed yet, because a PDF's text carries no links; on arXiv's web
version they are.

## Asking a question

The panel has one optional line: "Ask a question". Type a question, with or without a highlight, and press Enter.
The question narrows what is quoted, what is searched for and what the check asks. A quick answer in AHA's own
words comes first, labelled as such, and the checked quote cards follow it. One question gives one set of cards;
there is no conversation.

## Where AHA searches, and the optional keys

Claude's own web search always runs. Three more sources can run beside it. Each
needs a key in `server/.env`; leave a key out and that source is simply skipped.

| Line in `server/.env` | What it adds |
|---|---|
| `S2_API_KEY=...` (optional even for this one) | Semantic Scholar, for papers. It works with no key, only slower and with stricter limits. Used in paper mode. |
| `EXA_API_KEY=...` or `BRAVE_API_KEY=...` | A second web search that ranks by meaning (Exa) or from an independent index (Brave), so results are not only the popular ones. |
| `GEMINI_API_KEY=...` | A "Google Search answer" box: Gemini's answer grounded in Google Search. `AHA_GEMINI_MODEL` picks the model. Needs billing turned on in Google AI Studio. |

Every page that comes back from Claude, Semantic Scholar, Exa or Brave is
fetched and its quotes are checked word for word, as before. Sources are ranked
by kind (a cited source first, then papers, reference works, documentation),
never blocked.

The Google box is different on purpose. Google's terms for grounded answers do
not allow using its links to fetch or scrape pages, mixing them into other
results, or storing them. So AHA shows that answer in a box of its own, exactly
as Google gave it, with Google's search chip, and does nothing else with it: no
fetching, no ranking, no map entry, no log. If you click one of its links, the
page opens like any other page and AHA works on it as usual.

## Paper or web page

The panel shows a small label under the question box: "Paper · arXiv",
"Paper · PDF", "Paper · journal", "Paper" or "Web page". AHA works it out from
the page itself with no model call: the address (arXiv, a DOI), the page's own
`citation_*` labels, AHA's PDF reader, or a reference list together with an
abstract. Click the label to switch. In paper mode the paper's own references
and Semantic Scholar are searched first; in web mode the open web is.

## A walk that checks itself

`browser_test/walk.py` drives the real extension and the real server over real
pages, and prints pass or fail for every step of every hop: cards came back,
each quote is word for word on the page it names (pages elsewhere are fetched
again, separately from the server's own check), Go there lands on the quote,
the highlight is painted again after a reload, Follow lands on the quote in the
source, the link shows from the far end, and the map holds every page.

```bash
cd server      # stop your own AHA server first: the walk starts one with a throwaway map
uv run --env-file .env --with playwright python ../browser_test/walk.py \
    --start https://arxiv.org/html/2511.08544 --phrase "isotropic Gaussian" --hops 3 --out walk.md
```

It costs one real Find per hop. Add `--show` to watch. `--fake` runs the same
loop on the test pages with no Claude and no internet. It does not judge
whether a quote truly explains the highlight; it lists each card's kind and
whether the judge marked it partial, for you to read.
