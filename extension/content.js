// The page layer. Three jobs:
//   1. tell the panel what the reader has highlighted (with a little text around it)
//   2. hand over the page's text, split into sections by its headings
//   3. scroll to a quote on the page and flash it
(() => {
  const BLOCKS = "p, li, blockquote, pre, figcaption, dd, dt, td, th";
  const HEADINGS = "h1, h2, h3, h4, h5, h6";
  const SKIP = "nav, footer, aside, script, style, noscript, template, [hidden], [aria-hidden='true']";
  const CONTEXT = 120; // characters kept before and after a highlight

  const squash = (s) => s.replace(/\s+/g, " ").trim();

  // ---- 1. the highlight -------------------------------------------------
  function currentSelection() {
    const sel = window.getSelection();
    if (!sel || sel.isCollapsed || !sel.rangeCount) return null;
    const text = squash(sel.toString());
    if (!text || text.length > 400) return null;
    const range = sel.getRangeAt(0);
    let block = range.commonAncestorContainer;
    if (block.nodeType !== Node.ELEMENT_NODE) block = block.parentElement;
    block = block?.closest(`${BLOCKS}, ${HEADINGS}, div, section, article`) || document.body;
    const before = document.createRange();
    before.setStart(block, 0);
    before.setEnd(range.startContainer, range.startOffset);
    const after = document.createRange();
    after.setStart(range.endContainer, range.endOffset);
    after.setEnd(block, block.childNodes.length);
    return {
      text,
      prefix: before.toString().replace(/\s+/g, " ").slice(-CONTEXT),
      suffix: after.toString().replace(/\s+/g, " ").slice(0, CONTEXT),
    };
  }

  let timer = null;
  document.addEventListener("selectionchange", () => {
    clearTimeout(timer);
    timer = setTimeout(() => {
      const selection = currentSelection();
      if (selection) chrome.runtime.sendMessage({ type: "selection", selection }).catch(() => {});
    }, 250);
  });

  // ---- 2. the page's text -----------------------------------------------
  function pageSections() {
    const root = document.querySelector("article, main, [role='main']") || document.body;
    const sections = [{ heading: "", id: "", parts: [] }];
    for (const el of root.querySelectorAll(`${HEADINGS}, ${BLOCKS}`)) {
      if (el.closest(SKIP)) continue;
      if (el.matches(HEADINGS)) {
        const heading = squash(el.innerText || el.textContent || "");
        if (heading) sections.push({ heading, id: el.id || el.closest("[id]")?.id || "", parts: [] });
        continue;
      }
      if (el.querySelector(BLOCKS)) continue; // its inner blocks will be read on their own
      const text = squash(el.innerText || el.textContent || "");
      if (text) sections[sections.length - 1].parts.push(text);
    }
    return sections
      .filter((s) => s.parts.length)
      .map((s) => ({ heading: s.heading, id: s.id, text: s.parts.join("\n\n") }));
  }

  // ---- 3. scroll to a quote and flash it --------------------------------
  const fold = (ch) => {
    if (/\s/.test(ch)) return " ";
    if ("‘’‚‛".includes(ch)) return "'";
    if ("“”„".includes(ch)) return '"';
    if ("‐‑‒–—−".includes(ch)) return "-";
    return ch;
  };

  // The page's visible text as one whitespace-collapsed string, with a map
  // from each character back to its text node and offset.
  function textIndex() {
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT, {
      acceptNode: (n) => (n.parentElement?.closest(SKIP) ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT),
    });
    let text = "";
    const map = [];
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const data = node.data;
      for (let i = 0; i < data.length; i++) {
        const ch = fold(data[i]);
        if (ch === " " && (text === "" || text.endsWith(" "))) continue;
        text += ch;
        map.push([node, i]);
      }
    }
    return { text, map };
  }

  function goTo(quote) {
    const needle = squash([...quote].map(fold).join(""));
    if (!needle) return false;
    const { text, map } = textIndex();
    let at = text.indexOf(needle);
    let length = needle.length;
    if (at < 0) { // fall back to the quote's opening words
      length = Math.min(60, needle.length);
      at = text.indexOf(needle.slice(0, length));
    }
    if (at < 0) return false;
    const [startNode, startOffset] = map[at];
    const [endNode, endOffset] = map[at + length - 1];
    const range = document.createRange();
    range.setStart(startNode, startOffset);
    range.setEnd(endNode, endOffset + 1);
    startNode.parentElement?.scrollIntoView({ behavior: "smooth", block: "center" });
    if (window.CSS?.highlights && window.Highlight) {
      CSS.highlights.set("aha-flash", new Highlight(range));
      setTimeout(() => CSS.highlights.delete("aha-flash"), 4000);
    }
    return true;
  }

  chrome.runtime.onMessage.addListener((message, _sender, reply) => {
    if (message.type === "get-page") {
      reply({ url: location.href, title: document.title, sections: pageSections(), selection: currentSelection() });
    } else if (message.type === "go-to") {
      reply({ found: goTo(message.quote) });
    }
  });
})();
