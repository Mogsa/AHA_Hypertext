// The coordinator. It opens the panel, talks to the local server for pages
// (a page script cannot), and opens a page at an exact passage.
const SERVER = "http://127.0.0.1:8765";
const bare = (url) => (url || "").split("#")[0];

chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true }).catch(console.error);

chrome.commands.onCommand.addListener((command) => {
  if (command === "find") chrome.runtime.sendMessage({ type: "find-command" }).catch(() => {});
});

// Ask a tab to scroll to a quote, retrying while the page is still loading.
async function goTo(tabId, quote, tries = 12) {
  for (let i = 0; i < tries; i++) {
    const reply = await chrome.tabs.sendMessage(tabId, { type: "go-to", quote }).catch(() => null);
    if (reply?.found) return true;
    await new Promise((r) => setTimeout(r, 500));
  }
  return false;
}

// Open `url` (reusing a tab that already shows it) and land on `quote`.
// `from` = {tabId, title, quote}: where the reader came from, kept for the Back bar.
async function openAt({ url, quote, from }) {
  const tabs = await chrome.tabs.query({});
  let tab = tabs.find((t) => bare(t.url) === bare(url));
  if (tab) {
    await chrome.tabs.update(tab.id, { active: true });
    await chrome.windows.update(tab.windowId, { focused: true }).catch(() => {});
  } else {
    tab = await chrome.tabs.create({ url });
  }
  if (from && from.tabId !== tab.id) await chrome.storage.session.set({ [`origin:${tab.id}`]: from });
  const found = quote ? await goTo(tab.id, quote) : true;
  return { tabId: tab.id, found };
}

chrome.runtime.onMessage.addListener((message, _sender, reply) => {
  if (message.type === "open-at") {
    openAt(message).then(reply, () => reply({ found: false }));
    return true; // reply comes later
  }
  if (message.type === "page-anchors") {
    fetch(`${SERVER}/api/graph?url=${encodeURIComponent(message.url)}`)
      .then((r) => r.json())
      .then(reply, () => reply({ anchors: [], backlinks: [] }));
    return true;
  }
});

chrome.tabs.onRemoved.addListener((tabId) => chrome.storage.session.remove(`origin:${tabId}`));
