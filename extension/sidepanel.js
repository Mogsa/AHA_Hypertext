// The panel: shows the highlighted words, asks the local server for cards,
// and draws them as they arrive. Quote first; the model's line is the caption.
const SERVER = "http://127.0.0.1:8765";

const $ = (id) => document.getElementById(id);
const wordsEl = $("words"), findBtn = $("find"), statusEl = $("status");
const groups = { page: $("group-page"), elsewhere: $("group-elsewhere"), own: $("group-own") };

let selection = null; // {text, prefix, suffix}
let tabId = null;     // the tab the selection came from
let run = 0;          // lets a newer Find cancel the drawing of an older one

function setStatus(text, isError = false) {
  statusEl.textContent = text;
  statusEl.classList.toggle("error", isError);
}

function showSelection(sel, fromTab) {
  selection = sel;
  tabId = fromTab;
  wordsEl.textContent = sel.text;
  wordsEl.classList.remove("empty");
  findBtn.disabled = false;
}

function clearCards() {
  for (const g of Object.values(groups)) {
    g.hidden = true;
    g.querySelector(".cards").replaceChildren();
  }
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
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

function drawCard(card, fromTab) {
  const node = el("div", "card");
  if (card.group === "own") {
    node.append(el("p", "own-label", "AHA's own words. No source was found for this, so check it."));
    node.append(el("p", "pointer", card.pointer));
  } else {
    node.append(el("blockquote", "quote", card.quote));
    if (card.pointer) node.append(el("p", "pointer", card.pointer));
    node.append(el("p", "source", [card.source_title, card.section].filter(Boolean).join(" · ")));

    const actions = el("div", "actions");
    if (card.section_text) {
      const stretchBtn = el("button", "", "Stretch");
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
      const goBtn = el("button", "", "Go there");
      goBtn.onclick = async () => {
        const reply = await chrome.tabs.sendMessage(fromTab, { type: "go-to", quote: card.quote }).catch(() => null);
        if (!reply?.found) setStatus("Could not find that passage on the page as it is now.", true);
      };
      actions.append(goBtn);
    } else if (card.url) {
      const openBtn = el("button", "", "Open");
      openBtn.onclick = () => chrome.tabs.create({ url: card.url });
      actions.append(openBtn);
    }
    node.append(actions);
  }
  const group = groups[card.group] || groups.elsewhere;
  group.hidden = false;
  group.querySelector(".cards").append(node);
}

async function find() {
  const mine = ++run;
  const [tab] = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
  const useTab = tab?.id;
  if (useTab == null) return;
  clearCards();
  setStatus("Reading the page…");

  const page = await chrome.tabs.sendMessage(useTab, { type: "get-page" }).catch(() => null);
  if (!page) return setStatus("AHA cannot read this page. Reload it once, or it may be a page Chrome protects (a PDF, the Web Store, a settings page).", true);
  const highlight = page.selection || (tabId === useTab ? selection : null);
  if (!highlight) return setStatus("Highlight some words first.");
  showSelection(highlight, useTab);
  if (!page.sections.length) return setStatus("No readable text found on this page.", true);

  setStatus("Looking for quotes…");
  let response;
  try {
    response = await fetch(`${SERVER}/api/find`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url: page.url, title: page.title, sections: page.sections, highlight }),
    });
  } catch {
    return setStatus("The AHA server is not running. Start it with: uv run python -m aha.server", true);
  }
  if (!response.ok) {
    const problem = await response.json().catch(() => ({}));
    return setStatus(problem.error || `Server error ${response.status}`, true);
  }

  // One JSON object per line, as each card is ready.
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
      if (message.card) { drawCard(message.card, useTab); count++; setStatus("Looking for more…"); }
      else if (message.error) return setStatus(message.error, true);
      else if (message.done) return setStatus(count ? "" : "Nothing found.");
    }
    if (done) return setStatus(count ? "" : "Nothing found.");
  }
}

chrome.runtime.onMessage.addListener((message, sender) => {
  if (message.type === "selection" && sender.tab) showSelection(message.selection, sender.tab.id);
  else if (message.type === "find-command") find();
});
findBtn.addEventListener("click", find);
document.addEventListener("keydown", (e) => { if (e.key === "Enter" && !findBtn.disabled) find(); });
