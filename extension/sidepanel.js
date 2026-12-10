// The side panel holds the trail. When the reader follows an outside answer,
// the source opens here as AHA read it, at the quote, beside the page they were
// reading. Each further Follow stacks one more step; the breadcrumb at the top
// goes back to any of them, and its first entry back to the page itself.
// Inside a source the reader can select words and press in or out again.
//
// With nothing followed, the panel says how to start and what is known about
// the page in the tab: where the reader came to it from, and the links that
// arrive here. The full Map opens only when asked for.
const SERVER = "http://127.0.0.1:8765";

const $ = (id) => document.getElementById(id);
const crumbsEl = $("crumbs"), stepsEl = $("steps"), backBtn = $("back");
const readerEl = $("reader"), docEl = $("doc"), siteEl = $("site"), iconEl = $("favicon"), originalEl = $("original"), readerStatusEl = $("reader-status");
const homeEl = $("home"), cameEl = $("came"), statusEl = $("status"), pdfBtn = $("open-pdf");

// The tab the panel works for. (?tab=<id> pins it: used by the browser test,
// where the panel is opened as an ordinary tab instead of beside the page.)
const pinned = Number(new URLSearchParams(location.search).get("tab")) || null;
const activeTab = async () =>
  pinned ? chrome.tabs.get(pinned) : (await chrome.tabs.query({ active: true, lastFocusedWindow: true }))[0];
const windowId = (async () => (pinned ? (await chrome.tabs.get(pinned)).windowId : (await chrome.windows.getCurrent()).id))();
const trailKey = async () => `trail:${await windowId}`;
const getTrail = async () => { const key = await trailKey(); return (await chrome.storage.session.get(key))[key] || null; };
const setTrail = async (trail) => chrome.storage.session.set({ [await trailKey()]: trail });

// A tab may show a web page or AHA's own PDF reader (reader.html?file=<address>).
const READER = chrome.runtime.getURL("reader.html");
const docUrl = (url) => (url?.startsWith(READER) ? new URL(url).searchParams.get("file") || "" : url || "");
const looksLikePdf = (url) => /\.pdf($|[?#])/i.test(url) || /^https?:\/\/([a-z]+\.)?arxiv\.org\/pdf\//.test(url);
const tell = (tab, message) =>
  chrome.tabs.sendMessage(tab, message)
    .catch(() => chrome.runtime.sendMessage({ ...message, forTab: tab }))
    .catch(() => null);
const squash = (s) => (s || "").replace(/\s+/g, " ").trim();
const hostOf = (url) => { try { return new URL(url).hostname.replace(/^www\./, ""); } catch { return ""; } };

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}

function setStatus(node, text, isError = false) {
  node.textContent = text;
  node.classList.toggle("error", isError);
}

// ---- the trail ---------------------------------------------------------------
let shown = null; // {url, title, sections}: the source on screen, for in and out inside it
const pages = new Map(); // url -> the page as AHA read it, so going back is instant

async function draw() {
  const trail = await getTrail();
  const step = trail && trail.at >= 0 ? trail.steps[trail.at] : null;
  crumbsEl.hidden = !step;
  readerEl.hidden = !step;
  homeEl.hidden = Boolean(step);
  if (!step) {
    shown = null;
    return refreshHome();
  }
  drawCrumbs(trail);
  await showStep(step);
}

function drawCrumbs(trail) {
  stepsEl.replaceChildren();
  const entries = [{ title: trail.origin.title || "Your page", at: -1 }, ...trail.steps.map((s, i) => ({ title: s.title, at: i }))];
  for (const entry of entries) {
    const item = el("li");
    const b = el("button", "", entry.title);
    b.title = entry.at < 0 ? `Back to “${trail.origin.quote}” on the page` : entry.title;
    if (entry.at === trail.at) b.setAttribute("aria-current", "step");
    b.onclick = () => goStep(entry.at);
    item.append(b);
    stepsEl.append(item);
  }
}

// Show step `at` of the trail; -1 returns to the page itself, at the words the reader left.
async function goStep(at) {
  const trail = await getTrail();
  if (!trail) return;
  trail.at = Math.max(-1, Math.min(at, trail.steps.length - 1));
  await setTrail(trail);
  if (trail.at < 0) {
    const there = await chrome.tabs.update(trail.origin.tabId, { active: true }).catch(() => null);
    if (there) {
      chrome.windows.update(there.windowId, { focused: true }).catch(() => {});
      tell(trail.origin.tabId, { type: "go-to", quote: trail.origin.quote });
    }
  }
}
backBtn.addEventListener("click", async () => { const trail = await getTrail(); if (trail) goStep(trail.at - 1); });

async function readPage(url) {
  if (pages.has(url)) return pages.get(url);
  const response = await fetch(`${SERVER}/api/read?url=${encodeURIComponent(url)}`).catch(() => null);
  if (!response) throw new Error("The AHA server is not running. Start it with: uv run python -m aha.server");
  const page = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(page.error || `Server error ${response.status}`);
  pages.set(url, page);
  return page;
}

async function showStep(step) {
  siteEl.textContent = hostOf(step.url);
  iconEl.hidden = false;
  iconEl.src = `${chrome.runtime.getURL("/_favicon/")}?pageUrl=${encodeURIComponent(step.url)}&size=16`;
  originalEl.href = step.url;
  if (shown?.step === step.url + step.quote) return;
  docEl.replaceChildren();
  setStatus(readerStatusEl, "Reading the page…");
  let page;
  try {
    page = await readPage(step.url);
  } catch (e) {
    shown = null;
    return setStatus(readerStatusEl, `${e.message} Open the original to read it there.`, true);
  }
  setStatus(readerStatusEl, "");
  shown = { url: page.url || step.url, title: page.title || step.title, sections: page.sections, step: step.url + step.quote };
  docEl.append(el("h1", "", page.title || step.title));
  for (const section of page.sections) {
    if (section.heading) {
      const h = el("h2", "", section.heading);
      if (section.id) h.id = section.id;
      docEl.append(h);
    }
    for (const part of section.text.split(/\n\s*\n/)) if (part.trim()) docEl.append(el("p", "", part.trim()));
  }
  paintSaved();
  const here = rangeFor(step.quote);
  if (here) {
    CSS.highlights.set("aha-here", new Highlight(here));
    here.startContainer.parentElement.scrollIntoView({ block: "center" });
  } else {
    CSS.highlights.delete("aha-here");
    setStatus(readerStatusEl, "The quote is not in this reader view. Open the original to look for it there.");
  }
}

originalEl.addEventListener("click", async (e) => {
  e.preventDefault();
  const trail = await getTrail();
  const step = trail?.steps[trail.at];
  if (!step) return;
  const before = trail.at > 0 ? trail.steps[trail.at - 1] : trail.origin;
  // The source becomes the page being read: a real tab, at the quote, with Back to where the step started.
  chrome.runtime.sendMessage({ type: "open-at", url: step.url, quote: step.quote, from: { tabId: trail.origin.tabId, title: before.title, quote: step.from } });
});

// ---- quotes inside the reader view --------------------------------------------
const fold = (ch) => {
  if (/\s/.test(ch)) return " ";
  if ("‘’‚‛".includes(ch)) return "'";
  if ("“”„".includes(ch)) return '"';
  if ("‐‑‒–—−".includes(ch)) return "-";
  return ch;
};
const folded = (s) => [...(s || "")].map(fold).join("");

// The Range of `quote` in the reader view, or null. Each paragraph is one text node.
function rangeFor(quote) {
  const needle = squash(folded(quote));
  if (!needle) return null;
  for (const tries of [needle, needle.slice(0, 60)]) {
    if (tries.length < 12 && tries !== needle) continue;
    for (const p of docEl.querySelectorAll("p, h2")) {
      const node = p.firstChild;
      if (!node) continue;
      const at = folded(node.data).indexOf(tries);
      if (at < 0) continue;
      const range = document.createRange();
      range.setStart(node, at);
      range.setEnd(node, Math.min(node.data.length, at + needle.length));
      return range;
    }
  }
  return null;
}

async function paintSaved() {
  if (!shown) return;
  const saved = await chrome.runtime.sendMessage({ type: "page-anchors", url: shown.url }).catch(() => null);
  const ranges = (saved?.anchors || []).map((a) => rangeFor(a.quote)).filter(Boolean);
  if (ranges.length) CSS.highlights.set("aha-saved", new Highlight(...ranges));
  else CSS.highlights.delete("aha-saved");
}

function flash(quote) {
  const range = rangeFor(quote);
  if (!range) return false;
  range.startContainer.parentElement.scrollIntoView({ behavior: "smooth", block: "center" });
  CSS.highlights.set("aha-flash", new Highlight(range));
  clearTimeout(flash.timer);
  flash.timer = setTimeout(() => CSS.highlights.delete("aha-flash"), 4000);
  return true;
}

// What the reader selected inside the source, with a little text around it.
function selected() {
  const sel = getSelection();
  if (!sel || sel.isCollapsed || !sel.rangeCount || !shown) return null;
  const range = sel.getRangeAt(0);
  const block = range.commonAncestorContainer.nodeType === Node.TEXT_NODE ? range.commonAncestorContainer.parentElement : range.commonAncestorContainer;
  if (!docEl.contains(block)) return null;
  const text = squash(sel.toString());
  if (!text || text.length > 600) return null;
  const whole = block.textContent || "";
  const at = range.startContainer === range.endContainer && range.startContainer.parentElement === block ? range.startOffset : whole.indexOf(sel.toString());
  return {
    text,
    prefix: squash(whole.slice(0, Math.max(0, at))).slice(-120),
    suffix: squash(whole.slice(Math.max(0, at) + sel.toString().length)).slice(0, 120),
    cited: [],
  };
}

window.AHA_POP({
  selection: selected,
  page: () => shown,
  mode: () => (/arxiv\.org|\.pdf($|[?#])/i.test(shown?.url || "") ? "paper" : "web"),
  goThere: (card) => flash(card.quote),
  follow: async (card, asked) => {
    chrome.runtime.sendMessage({
      type: "follow", fromPanel: true, windowId: await windowId, card,
      from: { url: shown.url, title: shown.title, quote: asked.highlight.text, anchor: asked.anchor },
    });
  },
  saved: () => paintSaved(),
});

// ---- home: nothing followed yet ------------------------------------------------
// Chrome's PDF viewer shows AHA no text. Offer to open the PDF where AHA can read it.
function offerPdf(tab) {
  const arxiv = /arxiv\.org\/pdf\//.test(tab.url || "");
  setStatus(statusEl, arxiv
    ? "This is a PDF in Chrome's viewer, which AHA cannot read. arXiv usually has the same paper as a web page."
    : "This is a PDF in Chrome's viewer, which AHA cannot read. AHA can open it in its own reader.");
  pdfBtn.textContent = arxiv ? "Open the readable version" : "Open in AHA's reader";
  pdfBtn.hidden = false;
  pdfBtn.onclick = () => {
    pdfBtn.hidden = true;
    setStatus(statusEl, "Opening…");
    chrome.runtime.sendMessage({ type: "open-readable", tabId: tab.id, url: tab.url });
  };
}

// The graph, shown locally: how the reader reached this page before, in one line each.
let homeRun = 0; // a newer refresh wins over an older one still waiting
async function refreshHome() {
  const mine = ++homeRun;
  const tab = await activeTab();
  if (!tab || mine !== homeRun) return;
  const lines = [];
  const key = `origin:${tab.id}`;
  const from = (await chrome.storage.session.get(key))[key];
  if (from) {
    const b = el("button", "came-line");
    b.append("← Back to ", el("span", "words", `“${from.quote}”`), ` in ${from.title || "the page you came from"}`);
    b.onclick = async () => {
      const there = await chrome.tabs.update(from.tabId, { active: true }).catch(() => null);
      if (!there) return setStatus(statusEl, "That tab was closed.", true);
      chrome.windows.update(there.windowId, { focused: true }).catch(() => {});
      tell(from.tabId, { type: "go-to", quote: from.quote });
    };
    b.id = "back-to";
    lines.push(b);
  }
  const saved = await chrome.runtime.sendMessage({ type: "page-anchors", url: docUrl(tab.url) }).catch(() => null);
  for (const link of saved?.backlinks || []) {
    const b = el("button", "came-line");
    b.append("You came here from ", el("span", "words", `“${link.from_quote}”`), ` in ${link.from_title || hostOf(link.from_url)}`);
    b.onclick = () => chrome.runtime.sendMessage({ type: "open-at", url: link.from_url, quote: link.from_quote });
    lines.push(b);
  }
  if (mine !== homeRun) return;
  cameEl.replaceChildren(...lines);
  cameEl.hidden = !lines.length;
  pdfBtn.hidden = true;
  setStatus(statusEl, "");
  const what = await tell(tab.id, { type: "what" });
  if (mine !== homeRun) return;
  if (what?.pdf || (!what && looksLikePdf(tab.url || ""))) offerPdf(tab);
}

chrome.tabs.onActivated.addListener(() => { if (!homeEl.hidden) refreshHome(); });
chrome.tabs.onUpdated.addListener((_id, change) => { if (change.status === "complete" && !homeEl.hidden) refreshHome(); });
chrome.storage.session.onChanged.addListener(async (changes) => { if (changes[await trailKey()]) draw(); });
$("map").addEventListener("click", async () => {
  const url = chrome.runtime.getURL("map.html");
  const [open] = await chrome.tabs.query({ url });
  if (open) chrome.tabs.update(open.id, { active: true }).then(() => chrome.tabs.reload(open.id));
  else chrome.tabs.create({ url });
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Backspace" && e.altKey) backBtn.click();
});
draw();
