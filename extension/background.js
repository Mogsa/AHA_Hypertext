// The coordinator. It opens the panel, talks to the local server for pages
// (a page script cannot), keeps the trail of followed sources, and opens a
// page at an exact passage.
const SERVER = "http://127.0.0.1:8765";
const bare = (url) => (url || "").split("#")[0];

chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true }).catch(console.error);

// Alt+A: show the in and out chips for the words selected on the page.
chrome.commands.onCommand.addListener(async (command, tab) => {
  if (command !== "find") return;
  const target = tab || (await chrome.tabs.query({ active: true, lastFocusedWindow: true }))[0];
  if (target?.id != null) tell(target.id, { type: "show-chips" });
});

// ---- asking the server: one port per question, one message per line --------
const OFFLINE = "The AHA server is not running. Start it with: uv run python -m aha.server";
chrome.runtime.onConnect.addListener((port) => {
  if (port.name !== "aha-ask") return;
  const stop = new AbortController();
  port.onDisconnect.addListener(() => stop.abort());
  const send = (m) => { try { port.postMessage(m); } catch { stop.abort(); } };
  port.onMessage.addListener(async (body) => {
    let response;
    try {
      response = await fetch(`${SERVER}/api/find`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), signal: stop.signal,
      });
    } catch {
      if (!stop.signal.aborted) send({ error: OFFLINE });
      return;
    }
    if (!response.ok) {
      const problem = await response.json().catch(() => ({}));
      return send({ error: problem.error || `Server error ${response.status}` });
    }
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    try {
      for (;;) {
        const { value, done } = await reader.read();
        buffer += decoder.decode(value || new Uint8Array(), { stream: !done });
        const lines = buffer.split("\n");
        buffer = lines.pop();
        for (const line of lines) if (line.trim()) send(JSON.parse(line));
        if (done) return send({ done: true });
      }
    } catch {
      if (!stop.signal.aborted) send({ done: true });
    }
  });
});

const postJSON = (path, body) =>
  fetch(SERVER + path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
    .then((r) => (r.ok ? r.json() : null))
    .catch(() => null);

// ---- the trail --------------------------------------------------------------
// One per window, in storage.session under trail:<windowId>:
//   {origin: {tabId, url, title, quote}, steps: [{url, title, quote, from}], at}
// `at` is the step the side panel shows; -1 means none (the panel's home view).
// Following from the page starts a new trail; following from the panel's
// reader view adds a step after the one shown (dropping any steps beyond it).
async function follow(windowId, { card, from, tabId, fromPanel }) {
  const key = `trail:${windowId}`;
  // A card names its source "site: title"; the breadcrumb wants the title alone.
  const title = (card.source_title || "").replace(/^[^:\s]+: /, "") || new URL(card.url).hostname;
  const step = { url: card.url, title, quote: card.quote, from: from.quote };
  let trail = (await chrome.storage.session.get(key))[key];
  if (fromPanel && trail) {
    trail.steps = trail.steps.slice(0, trail.at + 1).concat(step);
  } else {
    trail = { origin: { tabId, url: from.url, title: from.title, quote: from.quote }, steps: [step] };
  }
  trail.at = trail.steps.length - 1;
  await chrome.storage.session.set({ [key]: trail });
  return { ok: true };
}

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

chrome.runtime.onMessage.addListener((message, sender, reply) => {
  if (message.type === "follow") {
    const windowId = message.windowId ?? sender.tab?.windowId;
    // Open the panel at once, while Chrome still counts the reader's click as the reason.
    if (!message.fromPanel && windowId != null) chrome.sidePanel.open({ windowId }).catch(() => {});
    const tabId = message.tabId ?? sender.tab?.id ?? null;
    follow(windowId, { ...message, tabId }).then(reply, () => reply({ ok: false }));
    return true;
  }
  if (message.type === "save-link") {
    postJSON("/api/link", { from: message.from, to: message.to, kind: message.kind, pointer: message.pointer || "" }).then(reply);
    return true;
  }
  if (message.type === "pop-css") { // the chips' styles, for a page script (it cannot read extension files itself)
    Promise.all(["tokens.css", "pop.css"].map((f) => fetch(chrome.runtime.getURL(f)).then((r) => r.text())))
      .then((parts) => reply({ css: parts.join("\n") }), () => reply({ css: "" }));
    return true;
  }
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
