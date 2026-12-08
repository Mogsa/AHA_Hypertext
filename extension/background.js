// The coordinator. It opens the panel, talks to the local server for pages
// (a page script cannot), and opens a page at an exact passage.
const SERVER = "http://127.0.0.1:8765";
const bare = (url) => (url || "").split("#")[0];

chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true }).catch(console.error);

chrome.commands.onCommand.addListener((command) => {
  if (command === "find") chrome.runtime.sendMessage({ type: "find-command" }).catch(() => {});
});

// ---- PDFs -----------------------------------------------------------------
// Chrome's own PDF viewer hides the text from extensions, so AHA shows a PDF in
// its own reader page (reader.html?file=<address>), or, for an arXiv paper, on
// arXiv's web-page version of it when there is one.
const READER = chrome.runtime.getURL("reader.html");
const readerUrl = (url) => `${READER}?file=${encodeURIComponent(bare(url))}`;
// The document a tab shows: for the reader page, the PDF inside it.
const docUrl = (url) => (url?.startsWith(READER) ? new URL(url).searchParams.get("file") || "" : url || "");
const looksLikePdf = (url) => /\.pdf($|[?#])/i.test(url) || /^https?:\/\/([a-z]+\.)?arxiv\.org\/pdf\//.test(url);

async function arxivPage(url) {
  const paper = url.match(/^https?:\/\/(?:www\.|export\.)?arxiv\.org\/pdf\/([^?#]+?)(?:\.pdf)?(?:[?#].*)?$/)?.[1];
  if (!paper) return null;
  for (const page of [`https://arxiv.org/html/${paper}`, `https://ar5iv.labs.arxiv.org/html/${paper}`]) {
    const response = await fetch(page, { method: "HEAD" }).catch(() => null);
    // ar5iv sends a paper it could not convert back to arxiv.org, so check where we ended up
    if (response?.ok && new URL(response.url).hostname === new URL(page).hostname) return page;
  }
  return null;
}

// Where to show `url` so that AHA can read it.
const readable = async (url) => (await arxivPage(url)) || readerUrl(url);

// Send a message to the page in a tab: a web page (content script) or AHA's reader page.
const tell = (tabId, message) =>
  chrome.tabs.sendMessage(tabId, message)
    .catch(() => chrome.runtime.sendMessage({ ...message, forTab: tabId }))
    .catch(() => null);

// Ask a tab to scroll to a quote, retrying while the page is still loading.
// If the tab turns out to be showing a PDF in Chrome's viewer, move it to the reader.
async function goTo(tabId, quote, url, tries = 30) {
  let moved = false;
  for (let i = 0; i < tries; i++) {
    const reply = await tell(tabId, { type: "go-to", quote });
    if (reply?.found) return true;
    if (reply?.pdf && !moved) { moved = true; await chrome.tabs.update(tabId, { url: readerUrl(url) }); }
    await new Promise((r) => setTimeout(r, 500));
  }
  return false;
}

// Open `url` (reusing a tab that already shows it) and land on `quote`.
// `from` = {tabId, title, quote}: where the reader came from, kept for the Back bar.
async function openAt({ url, quote, from }) {
  const tabs = await chrome.tabs.query({});
  let tab = tabs.find((t) => bare(docUrl(t.url)) === bare(url));
  if (tab) {
    await chrome.tabs.update(tab.id, { active: true });
    await chrome.windows.update(tab.windowId, { focused: true }).catch(() => {});
  } else {
    tab = await chrome.tabs.create({ url: looksLikePdf(url) ? readerUrl(url) : url });
  }
  if (from && from.tabId !== tab.id) await chrome.storage.session.set({ [`origin:${tab.id}`]: from });
  const found = quote ? await goTo(tab.id, quote, url, tab.status === "complete" ? 6 : 30) : true;
  return { tabId: tab.id, found };
}

chrome.runtime.onMessage.addListener((message, _sender, reply) => {
  if (message.type === "open-at") {
    openAt(message).then(reply, () => reply({ found: false }));
    return true; // reply comes later
  }
  if (message.type === "open-readable") { // the reader asked to see this tab's PDF in a form AHA can read
    readable(message.url).then((url) => chrome.tabs.update(message.tabId, { url })).then(() => reply({ ok: true }), () => reply({ ok: false }));
    return true;
  }
  if (message.type === "page-anchors") {
    fetch(`${SERVER}/api/graph?url=${encodeURIComponent(message.url)}`)
      .then((r) => r.json())
      .then(reply, () => reply({ anchors: [], backlinks: [] }));
    return true;
  }
});

chrome.tabs.onRemoved.addListener((tabId) => chrome.storage.session.remove(`origin:${tabId}`));
