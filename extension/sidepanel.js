// The panel: shows the highlighted words, asks the local server for cards,
// and draws them as they arrive. Quote first; the model's line is the caption.
// Go there and Follow save a link, so the map fills in as you move.
const SERVER = "http://127.0.0.1:8765";

const $ = (id) => document.getElementById(id);
const wordsEl = $("words"), findBtn = /** @type {HTMLButtonElement} */ ($("find")), statusEl = $("status"), backBtn = $("back");
const viewEl = $("view"), cardsEl = $("cards"), whereEl = $("where"), pagerEl = $("pager");
const backlinksEl = $("group-backlinks"), trailEl = $("trail"), pdfBtn = $("open-pdf");
const WHERE = { page: "In this page", elsewhere: "Elsewhere", own: "No quote found", answer: "Quick answer" };
const questionEl = /** @type {HTMLInputElement} */ ($("question")), modeBtn = $("mode"), skeletonEl = $("skeleton"), googleEl = /** @type {HTMLDetailsElement} */ ($("google")), iconEl = /** @type {HTMLImageElement} */ ($("favicon"));
const modes = new Map(); // tab -> {url, detected: {paper, why}, chosen: "paper" | "web" | null}

let selection = null; // {text, prefix, suffix}
let tabId = null;     // the tab the selection came from
let run = 0;          // lets a newer Find cancel the drawing of an older one
let shown = 0;        // which card is on screen; the rest wait behind the arrows

// The tab the panel works on. (?tab=<id> pins it: used by the browser test,
// where the panel is opened as an ordinary tab instead of beside the page.)
const pinned = Number(new URLSearchParams(location.search).get("tab")) || null;
const activeTab = async () =>
  pinned ? chrome.tabs.get(pinned) : (await chrome.tabs.query({ active: true, lastFocusedWindow: true }))[0];

// A tab may show a web page or AHA's own PDF reader (reader.html?file=<address>).
const READER = chrome.runtime.getURL("reader.html");
const docUrl = (url) => (url?.startsWith(READER) ? new URL(url).searchParams.get("file") || "" : url || "");
const looksLikePdf = (url) => /\.pdf($|[?#])/i.test(url) || /^https?:\/\/([a-z]+\.)?arxiv\.org\/pdf\//.test(url);
const tell = (tab, message) =>
  chrome.tabs.sendMessage(tab, message)
    .catch(() => chrome.runtime.sendMessage({ ...message, forTab: tab }))
    .catch(() => null);

// Chrome's PDF viewer shows AHA no text. Offer to open the PDF where AHA can read it.
function offerPdf(tab) {
  const arxiv = /arxiv\.org\/pdf\//.test(tab.url || "");
  setStatus(arxiv
    ? "This is a PDF in Chrome's viewer, which AHA cannot read. arXiv usually has the same paper as a web page."
    : "This is a PDF in Chrome's viewer, which AHA cannot read. AHA can open it in its own reader.");
  pdfBtn.textContent = arxiv ? "Open the readable version" : "Open in AHA's reader";
  pdfBtn.hidden = false;
  pdfBtn.onclick = () => {
    pdfBtn.hidden = true;
    setStatus("Opening…");
    chrome.runtime.sendMessage({ type: "open-readable", tabId: tab.id, url: tab.url });
  };
}

// Paper or web page? The page layer guesses for free (address, the page's own
// labels, a reference list); the reader can overrule it with one click.
const modeOf = (tab) => { const m = modes.get(tab); return m ? m.chosen || (m.detected.paper ? "paper" : "web") : "web"; };
function noteKind(tab, url, kind) {
  const old = modes.get(tab);
  modes.set(tab, { url, detected: kind || { paper: false, why: "" }, chosen: old?.url === url ? old.chosen : null });
}
function drawMode(tab) {
  const m = modes.get(tab);
  modeBtn.hidden = !m;
  if (!m) return;
  const paper = modeOf(tab) === "paper";
  modeBtn.textContent = paper ? ["Paper", m.detected.paper && m.detected.why].filter(Boolean).join(" · ") : "Web page";
  modeBtn.title = paper
    ? "Reading this as a paper: its own references and Semantic Scholar are searched first. Click to read it as a web page."
    : "Reading this as a web page: the open web is searched first. Click to read it as a paper.";
  modeBtn.onclick = () => { m.chosen = paper ? "web" : "paper"; drawMode(tab); };
}

function setStatus(text, isError = false) {
  statusEl.textContent = text;
  statusEl.classList.toggle("error", isError);
  pdfBtn.hidden = true;
}

function showSelection(sel, fromTab) {
  if (selection && sel.text !== selection.text) questionEl.value = ""; // a question belongs to the words it was asked about
  selection = sel;
  tabId = fromTab;
  wordsEl.textContent = sel.text;
  wordsEl.classList.remove("empty");
  findBtn.disabled = false;
}

function clearCards() {
  cardsEl.replaceChildren();
  viewEl.hidden = true;
  skeletonEl.hidden = true;
  googleEl.hidden = true;
  googleEl.open = false;
  shown = 0;
}

// Put card number `index` on screen and hide the others.
function show(index) {
  const all = /** @type {HTMLElement[]} */ ([...cardsEl.children]);
  if (!all.length) return;
  shown = Math.max(0, Math.min(index, all.length - 1));
  all.forEach((node, i) => { node.hidden = i !== shown; });
  const node = all[shown];
  whereEl.textContent = [WHERE[node.dataset.group], node.dataset.site, node.dataset.kind].filter(Boolean).join(" · ");
  iconEl.hidden = !node.dataset.icon;
  if (node.dataset.icon) iconEl.src = `${chrome.runtime.getURL("/_favicon/")}?pageUrl=${encodeURIComponent(node.dataset.icon)}&size=16`;
  $("count").textContent = `${shown + 1} of ${all.length}`;
  /** @type {HTMLButtonElement} */ ($("prev")).disabled = shown === 0;
  /** @type {HTMLButtonElement} */ ($("next")).disabled = shown === all.length - 1;
  pagerEl.hidden = all.length < 2;
  viewEl.hidden = false;
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}

async function postJSON(path, body) {
  const response = await fetch(SERVER + path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  return response.ok ? response.json() : null;
}

// Save "the reader went from their highlight to this card's quote".
function saveLink(from, card, page) {
  if (from == null) return Promise.resolve(null);
  const url = card.group === "page" ? page.url : card.url;
  const title = card.group === "page" ? page.title : card.source_title;
  return postJSON("/api/link", { from, to: { url, title, quote: card.quote, section: card.section }, kind: card.group, pointer: card.pointer }).catch(() => null);
}

// The section text with the quote marked, for Stretch.
function stretched(sectionText, quote) {
  const box = el("div", "stretch");
  const at = sectionText.indexOf(quote);
  if (at < 0) {
    box.textContent = sectionText;
  } else {
    box.append(sectionText.slice(0, at), el("mark", "", quote), sectionText.slice(at + quote.length));
  }
  return box;
}

// Google's answer goes in a box of its own, as Google gave it: the text
// unchanged, its links as plain links that open in a new tab, and Google's own
// search chip. AHA does not fetch, rank, save or count clicks on any of it.
function drawGoogle(card) {
  $("google-text").textContent = card.pointer || "";
  const list = $("google-links");
  list.replaceChildren();
  for (const link of card.extra?.links || []) {
    if (!/^https?:/.test(link.url || "")) continue;
    const a = el("a", "", link.title || link.url);
    a.href = link.url; a.target = "_blank"; a.rel = "noopener noreferrer";
    const item = el("li");
    item.append(a);
    list.append(item);
  }
  const chip = /** @type {HTMLIFrameElement} */ ($("google-chip"));
  chip.hidden = !card.extra?.chip;
  chip.srcdoc = card.extra?.chip ? `<base target="_blank">${card.extra.chip}` : "";
  googleEl.hidden = false;
}

// ctx = {tab, page, highlight, anchor()}: where this card was asked from.
function drawCard(card, ctx) {
  skeletonEl.hidden = true;
  if (card.group === "google") return drawGoogle(card);
  const node = el("div", "card");
  node.dataset.group = WHERE[card.group] ? card.group : "elsewhere";
  if (card.group === "elsewhere" && card.url) try { node.dataset.site = new URL(card.url).hostname.replace(/^www\./, ""); } catch {}
  // What kind of source this is. A source the author of this page cited is said so first.
  if (card.group === "elsewhere") node.dataset.kind = card.cited ? "cited by this page" : card.source_kind || "";
  if (card.group === "elsewhere" && card.url) node.dataset.icon = card.url;
  else if (card.group === "page") node.dataset.icon = ctx.page.url;
  if (card.group === "answer") {
    node.classList.add("own");
    node.append(el("p", "own-label", "AHA's own words, not a source. The quotes that follow are the check."));
    node.append(el("p", "pointer", card.pointer));
  } else if (card.group === "own") {
    node.classList.add("own");
    node.append(el("p", "own-label", "AHA's own words. No source was found for this, so check it."));
    node.append(el("p", "pointer", card.pointer));
  } else {
    const quote = el("blockquote", "quote", card.quote);
    node.append(quote);
    if (card.quote.length > 420) { // a long quote is cut short until asked for
      quote.classList.add("clamped");
      const more = el("button", "more", "more");
      more.onclick = () => { more.textContent = quote.classList.toggle("clamped") ? "more" : "less"; };
      node.append(more);
    }
    if (card.pointer) node.append(el("p", "pointer", card.pointer));
    if (card.fit === "partial") node.append(el("p", "partial", "Related, but may not explain it."));
    node.append(el("p", "source", [card.source_title, card.section].filter(Boolean).join(" · ")));

    const actions = el("div", "actions");
    const act = (button) => actions.prepend(button); // the one main action comes first
    if (card.section_text) {
      const stretchBtn = el("button", "quiet", "Stretch");
      stretchBtn.title = "Unfold the passage around this quote";
      let open = null;
      stretchBtn.onclick = () => {
        if (open) { open.remove(); open = null; stretchBtn.textContent = "Stretch"; return; }
        open = stretched(card.section_text, card.quote);
        node.append(open);
        stretchBtn.textContent = "Fold";
        open.querySelector("mark")?.scrollIntoView({ block: "center" });
      };
      actions.append(stretchBtn);
    }
    if (card.group === "page") {
      const goBtn = el("button", "primary", "Go there");
      goBtn.onclick = async () => {
        await saveLink(ctx.anchor(), card, ctx.page);
        const reply = await tell(ctx.tab, { type: "go-to", quote: card.quote });
        if (!reply?.found) setStatus("Could not find that passage on the page as it is now.", true);
        tell(ctx.tab, { type: "repaint" });
      };
      act(goBtn);
    } else if (card.url) {
      const followBtn = el("button", "primary", "Follow");
      followBtn.title = "Open the source at this passage";
      followBtn.onclick = async () => {
        await saveLink(ctx.anchor(), card, ctx.page);
        const from = { tabId: ctx.tab, title: ctx.page.title, quote: ctx.highlight?.text || "" };
        const reply = await chrome.runtime.sendMessage({ type: "open-at", url: card.url, quote: card.quote, from });
        if (reply && !reply.found) setStatus("Opened the page, but could not find the exact passage on it.", true);
      };
      act(followBtn);
    }
    node.append(actions);
  }
  cardsEl.append(node);
  show(shown); // stay on the card being read; only the count changes
}

async function find() {
  const mine = ++run;
  const tab = await activeTab();
  const useTab = tab?.id;
  if (useTab == null) return;
  clearCards();
  setStatus("Reading the page…");

  const page = await tell(useTab, { type: "get-page" });
  if (page?.pdf || (!page && looksLikePdf(tab.url || ""))) return offerPdf(tab);
  if (page) { noteKind(useTab, page.url, page.kind); drawMode(useTab); }
  if (!page) return setStatus("AHA cannot read this page. Reload it once, or it may be a page Chrome protects (the Web Store, a settings page).", true);
  const highlight = page.selection || (tabId === useTab ? selection : null);
  const question = questionEl.value.trim();
  if (!highlight && !question) return setStatus("Highlight some words, or type a question.");
  if (highlight) showSelection(highlight, useTab);
  questionEl.value = question;
  if (!page.sections.length) return setStatus("No readable text found on this page.", true);

  setStatus("Looking for quotes…");
  // Nothing for a moment, then the outline of a card, so a short wait does not flicker.
  const waiting = setTimeout(() => { if (mine === run && !cardsEl.children.length) skeletonEl.hidden = false; }, 300);
  try { await ask(mine, useTab, page, highlight, question); }
  finally { clearTimeout(waiting); if (mine === run) skeletonEl.hidden = true; }
}

async function ask(mine, useTab, page, highlight, question) {
  let response;
  try {
    response = await fetch(`${SERVER}/api/find`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url: page.url, title: page.title, sections: page.sections, highlight, question, mode: modeOf(useTab) }),
    });
  } catch {
    return setStatus("The AHA server is not running. Start it with: uv run python -m aha.server", true);
  }
  if (!response.ok) {
    const problem = await response.json().catch(() => ({}));
    return setStatus(problem.error || `Server error ${response.status}`, true);
  }

  // One JSON object per line, as each card is ready.
  let anchor = null;
  const ctx = { tab: useTab, page, highlight, anchor: () => anchor };
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "", count = 0;
  for (;;) {
    const { value, done } = await reader.read();
    if (mine !== run) return reader.cancel();
    buffer += decoder.decode(value || new Uint8Array(), { stream: !done });
    const lines = buffer.split("\n");
    buffer = lines.pop();
    for (const text of lines) {
      if (!text.trim()) continue;
      const message = JSON.parse(text);
      if (message.anchor != null) { anchor = message.anchor; tell(useTab, { type: "repaint" }); }
      else if (message.card) { drawCard(message.card, ctx); count++; setStatus("Looking for more…"); }
      else if (message.error) return setStatus(message.error, true);
      else if (message.done) return setStatus(count ? "" : "Nothing found.");
    }
    if (done) return setStatus(count ? "" : "Nothing found.");
  }
}

// ---- Back bar and backlinks: where this tab was reached from ---------------
async function refreshTrail() {
  const tab = await activeTab();
  backBtn.hidden = true;
  trailEl.hidden = true;
  backlinksEl.hidden = true;
  if (!tab) return;
  if (!modes.has(tab.id)) modeBtn.hidden = true;
  // Walk back through "reached from" to the page the reader started on.
  const steps = [];
  for (let id = tab.id, seen = new Set(); steps.length < 12 && !seen.has(id); ) {
    seen.add(id);
    const key = `origin:${id}`;
    const from = /** @type {{tabId: number} | undefined} */ ((await chrome.storage.session.get(key))[key]);
    if (!from) break;
    steps.unshift(from);
    id = from.tabId;
  }
  const backTo = async (step) => {
    const there = await chrome.tabs.update(step.tabId, { active: true }).catch(() => null);
    if (!there) return setStatus("That tab was closed.", true);
    chrome.windows.update(there.windowId, { focused: true }).catch(() => {});
    tell(step.tabId, { type: "go-to", quote: step.quote });
  };
  // The trail: every page on the way here, oldest first, and how far out this is.
  trailEl.replaceChildren();
  trailEl.hidden = steps.length < 2;
  for (const step of steps) {
    const crumb = el("button", "", step.title || "a page");
    crumb.title = `Back to “${step.quote}”`;
    crumb.onclick = () => backTo(step);
    trailEl.append(crumb, " › ");
  }
  trailEl.append("here", el("span", "steps", `· ${steps.length} steps from where you started`));
  const origin = steps.at(-1);
  if (origin) {
    backBtn.textContent = `← Back to ${origin.title || "where you were"}`;
    backBtn.hidden = false;
    backBtn.onclick = () => backTo(origin);
  }
  const saved = await chrome.runtime.sendMessage({ type: "page-anchors", url: docUrl(tab.url) }).catch(() => null);
  const list = backlinksEl.querySelector(".cards");
  list.replaceChildren();
  const n = saved?.backlinks?.length || 0;
  backlinksEl.querySelector("summary").textContent = n === 1 ? "1 link arrives here" : `${n} links arrive here`;
  for (const link of saved?.backlinks || []) {
    const node = el("div", "backlink");
    node.append(el("blockquote", "quote", link.to_quote));
    node.append(el("p", "source", `from “${link.from_quote}” in ${link.from_title || link.from_url}`));
    node.onclick = () => chrome.runtime.sendMessage({ type: "open-at", url: link.from_url, quote: link.from_quote });
    list.append(node);
  }
  backlinksEl.hidden = !list.children.length;
  // Say so at once when the tab is a PDF that AHA cannot read where it is.
  const what = await tell(tab.id, { type: "what" });
  if (what && !what.pdf) noteKind(tab.id, docUrl(tab.url), what.kind);
  else modes.delete(tab.id);
  drawMode(tab.id);
  if (what?.pdf || (!what && looksLikePdf(tab.url || ""))) offerPdf(tab);
  else if (!pdfBtn.hidden) setStatus("");
}

chrome.tabs.onActivated.addListener(refreshTrail);
chrome.tabs.onUpdated.addListener((_id, change) => { if (change.status === "complete") refreshTrail(); });
refreshTrail();

chrome.runtime.onMessage.addListener((message, sender) => {
  if (message.type === "selection" && (sender.tab || message.tabId != null)) showSelection(message.selection, sender.tab?.id ?? message.tabId);
  else if (message.type === "find-command") find();
});
findBtn.addEventListener("click", find);
questionEl.addEventListener("input", () => { findBtn.disabled = !selection && !questionEl.value.trim(); });
$("map").addEventListener("click", async () => {
  const url = chrome.runtime.getURL("map.html");
  const [open] = await chrome.tabs.query({ url });
  if (open) chrome.tabs.update(open.id, { active: true }).then(() => chrome.tabs.reload(open.id));
  else chrome.tabs.create({ url });
});
$("prev").addEventListener("click", () => show(shown - 1));
$("next").addEventListener("click", () => show(shown + 1));
document.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !findBtn.disabled) find();
  else if (e.target === questionEl) return; // the arrows move the caret while typing
  else if (e.key === "ArrowLeft") show(shown - 1);
  else if (e.key === "ArrowRight") show(shown + 1);
});
