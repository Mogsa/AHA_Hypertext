// The page layer. Five jobs:
//   1. read what the reader has highlighted (with a little text around it)
//   2. hand over the page's text, split into sections by its headings
//   3. scroll to a quote on the page and flash it
//   4. underline the passages the reader saved here before
//   5. put the two chips, in and out, at a selection (pop.js draws them)
// It runs on web pages as a content script, and inside AHA's own PDF reader
// (reader.html), which sets window.AHA_READER = {url, tabId, sections()}.
(() => {
  const READER = window.AHA_READER || null;
  const DOC_URL = READER ? READER.url : location.href;
  // Chrome draws PDFs in its own viewer, which gives a page script no text at all.
  const IS_PDF = !READER && document.contentType === "application/pdf";
  const BLOCKS = "p, li, blockquote, pre, figcaption, dd, dt, td, th";
  const HEADINGS = "h1, h2, h3, h4, h5, h6";
  const SKIP = "nav, footer, aside, script, style, noscript, template, [hidden], [aria-hidden='true']";
  const CONTEXT = 120; // characters kept before and after a highlight

  const squash = (s) => s.replace(/\s+/g, " ").trim();

  // ---- 1. the highlight -------------------------------------------------
  function currentSelection() {
    const sel = window.getSelection();
    if (!sel || sel.isCollapsed || !sel.rangeCount) return null;
    const range = sel.getRangeAt(0);
    let block = range.commonAncestorContainer;
    if (block.nodeType !== Node.ELEMENT_NODE) block = block.parentElement;
    block = block?.closest(`${BLOCKS}, ${HEADINGS}, div, section, article`) || document.body;

    let text, prefix, suffix;
    if (block !== document.body && block.querySelector(MATHS)) {
      // The browser's own text for maths is one glyph per line. Read the block
      // our way instead, so a formula is one token ($TeX$) and a selection that
      // touches part of a formula takes the whole of it.
      const { text: all, map } = textIndex(block);
      let from = -1, to = -1;
      for (let i = 0; i < map.length; i++) {
        const [node, offset, length] = map[i];
        const inside = offset < 0
          ? range.intersectsNode(node)
          : range.comparePoint(node, offset) === 0 && range.comparePoint(node, offset + length) === 0;
        if (!inside) continue;
        if (from < 0) from = i;
        to = i;
      }
      if (from < 0) return null;
      text = all.slice(from, to + 1).trim();
      prefix = all.slice(0, from).slice(-CONTEXT);
      suffix = all.slice(to + 1).slice(0, CONTEXT);
    } else {
      text = squash(sel.toString());
      const before = document.createRange();
      before.setStart(block, 0);
      before.setEnd(range.startContainer, range.startOffset);
      const after = document.createRange();
      after.setStart(range.endContainer, range.endOffset);
      after.setEnd(block, block.childNodes.length);
      prefix = before.toString().replace(/\s+/g, " ").slice(-CONTEXT);
      suffix = after.toString().replace(/\s+/g, " ").slice(0, CONTEXT);
    }
    if (!text || text.length > 600) return null;
    return { text, cited: citedNear(block), prefix, suffix };
  }

  // What the author linked or cited in the paragraph the reader is in. These
  // are the sources the author chose, so AHA reads them before searching.
  // A link to a reference-list entry on the same page ("[12]") is followed to
  // that entry: its words, and the first outside link in it.
  function citedNear(block) {
    if (!block || block === document.body) return [];
    const here = location.href.split("#")[0];
    const out = [];
    const add = (url, text) => {
      url = /^https?:/.test(url) && url.split("#")[0] !== here ? url : "";
      text = squash(text || "").slice(0, 300);
      if ((url || text.length > 20) && !out.some((c) => c.url === url && c.text === text)) out.push({ url, text });
    };
    for (const link of block.querySelectorAll("a[href]")) {
      if (out.length >= 8) break;
      if (link.href.split("#")[0] !== here) { add(link.href, link.textContent); continue; }
      const entry = link.hash.length > 1 ? document.getElementById(decodeURIComponent(link.hash.slice(1))) : null;
      if (!entry || entry.contains(block)) continue;
      const outside = [...entry.querySelectorAll("a[href]")].find((a) => /^https?:/.test(a.href) && a.href.split("#")[0] !== here);
      add(outside?.href || "", entry.textContent);
    }
    return out;
  }

  // ---- 2. the page's text -----------------------------------------------
  // An element's words. Where it holds maths, each formula becomes $TeX$.
  const readable = (el) => (el.querySelector(MATHS) ? textIndex(el).text.trim() : squash(el.innerText || el.textContent || ""));

  // A paper's tab title is not always its title (on arXiv it can be a figure caption).
  const pageTitle = () =>
    squash(document.querySelector("meta[name='citation_title']")?.content || document.querySelector("h1.ltx_title_document")?.textContent || "") || document.title;

  function pageSections() {
    const root = document.querySelector("article, main, [role='main']") || document.body;
    const sections = [{ heading: "", id: "", parts: [] }];
    for (const el of root.querySelectorAll(`${HEADINGS}, ${BLOCKS}`)) {
      if (el.closest(SKIP)) continue;
      if (el.matches(HEADINGS)) {
        const heading = readable(el);
        if (heading) sections.push({ heading, id: el.id || el.closest("[id]")?.id || "", parts: [] });
        continue;
      }
      if (el.querySelector(BLOCKS)) continue; // its inner blocks will be read on their own
      const text = readable(el);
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

  // ---- maths ------------------------------------------------------------
  // Web pages keep a formula's TeX somewhere next to the drawn glyphs. AHA
  // reads a formula as one token, $TeX$, never as loose glyphs: that is what a
  // person would type, what Claude reads well, and it is the same string here
  // and on the server (web.py does the same for pages it fetches).
  const MATHS = "math, .katex, mjx-container";
  const mathRoot = (el) => el?.closest(".katex, mjx-container") || el?.closest("math") || null;
  function mathTeX(root) {
    const math = root.matches("math") ? root : root.querySelector("math");
    let tex = math?.getAttribute("alttext")                                             // arXiv (LaTeXML), Wikipedia
      || root.querySelector("annotation[encoding='application/x-tex']")?.textContent;  // KaTeX, some MathJax
    if (!tex) {
      try { tex = JSON.parse(root.closest("[data-mw]")?.getAttribute("data-mw") || "{}").body?.extsrc; } catch { /* not JSON */ }
    }
    return squash(tex || root.getAttribute("aria-label") || math?.textContent || root.textContent || "");
  }

  // The visible text under `root` as one whitespace-collapsed string, with a
  // map from each character back to where it is: [text node, offset, length],
  // or [element, -1, 0] for the characters of a formula's token (or a line break).
  // Characters are folded as the server folds them (NFKC, plain quotes and dashes).
  function textIndex(root = document.body) {
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT, {
      acceptNode: (n) => {
        if (n.nodeType === Node.ELEMENT_NODE) {
          if (n.matches(SKIP) && !n.closest(MATHS)) return NodeFilter.FILTER_REJECT;
          return n.tagName === "BR" ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_SKIP;
        }
        return NodeFilter.FILTER_ACCEPT;
      },
    });
    let text = "";
    const map = [];
    const put = (raw, where) => {
      for (const part of raw.normalize("NFKC")) {
        const ch = fold(part);
        if (ch === "­") continue; // soft hyphen
        if (ch === " " && (text === "" || text.endsWith(" "))) continue;
        text += ch;
        map.push(where);
      }
    };
    let lastMath = null;
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      if (node.nodeType === Node.ELEMENT_NODE) { put(" ", [node, -1, 0]); continue; } // <br>
      const formula = mathRoot(node.parentElement);
      if (formula) {
        if (formula !== lastMath) {
          lastMath = formula;
          const tex = mathTeX(formula);
          if (tex) put(`$${tex}$`, [formula, -1, 0]);
        }
        continue; // the glyphs and the hidden TeX inside a formula are not read again
      }
      const data = node.data;
      for (let i = 0; i < data.length; ) {
        const ch = String.fromCodePoint(data.codePointAt(i));
        put(ch, [node, i, ch.length]);
        i += ch.length;
      }
    }
    return { text, map };
  }

  const folded = (s) => squash([...(s || "").normalize("NFKC")].map(fold).join(""));

  // How many characters two strings share, counted from the end (or the start).
  function shared(a, b, fromEnd) {
    let n = 0;
    const max = Math.min(a.length, b.length);
    if (fromEnd) while (n < max && a[a.length - 1 - n] === b[b.length - 1 - n]) n++;
    else while (n < max && a[n] === b[n]) n++;
    return n;
  }

  // The Range of a quote on this page (null if it is not here). When the
  // quote appears more than once, the words saved around it (prefix, suffix)
  // pick the right one.
  function rangeFor(quote, index = textIndex(), prefix = "", suffix = "") {
    const needle = folded(quote);
    if (!needle) return null;
    const { text, map } = index;
    let at = -1, length = needle.length;

    const places = [];
    for (let i = text.indexOf(needle); i >= 0 && places.length < 200; i = text.indexOf(needle, i + 1)) places.push(i);
    if (places.length === 1 || (places.length && !prefix && !suffix)) {
      at = places[0];
    } else if (places.length) {
      const before = folded(prefix), after = folded(suffix);
      let best = -1;
      for (const i of places) {
        const score = shared(text.slice(Math.max(0, i - before.length - 1), i).trimEnd(), before, true)
          + shared(text.slice(i + length, i + length + after.length + 1).trimStart(), after, false);
        if (score > best) { best = score; at = i; }
      }
    }

    // Same words but spaced differently (a PDF read by two different programs):
    // compare with every space taken out.
    let end = at + length - 1;
    if (at < 0) {
      const tight = needle.replace(/ /g, "");
      if (tight.length >= 12) {
        if (!index.tight) {
          index.tight = { text: "", back: [] };
          for (let i = 0; i < text.length; i++) if (text[i] !== " ") { index.tight.text += text[i]; index.tight.back.push(i); }
        }
        const found = index.tight.text.indexOf(tight);
        if (found >= 0) { at = index.tight.back[found]; end = index.tight.back[found + tight.length - 1]; }
      }
    }
    for (const size of [80, 40]) { // fall back to the quote's opening words
      if (at >= 0 || needle.length <= size) break;
      at = text.indexOf(needle.slice(0, size));
      end = at + size - 1;
    }
    if (at < 0) return null;
    const [startNode, startOffset] = map[at];
    const [endNode, endOffset, endLength] = map[end];
    const range = document.createRange();
    if (startOffset < 0) range.setStartBefore(startNode); // a formula (or line break): take the whole of it
    else range.setStart(startNode, startOffset);
    if (endOffset < 0) range.setEndAfter(endNode);
    else range.setEnd(endNode, endOffset + endLength);
    return range;
  }

  const canPaint = () => Boolean(window.CSS?.highlights && window.Highlight);

  function goTo(quote) {
    const range = rangeFor(quote);
    if (!range) return false;
    range.startContainer.parentElement?.scrollIntoView({ behavior: "smooth", block: "center" });
    if (canPaint()) {
      CSS.highlights.set("aha-flash", new Highlight(range));
      clearTimeout(goTo.timer); // an earlier flash must not cut this one short
      goTo.timer = setTimeout(() => CSS.highlights.delete("aha-flash"), 4000);
    }
    return true;
  }

  // ---- 4. repaint what the reader saved on this page ---------------------
  async function repaint() {
    if (!canPaint()) return 0;
    const saved = await chrome.runtime.sendMessage({ type: "page-anchors", url: DOC_URL }).catch(() => null);
    const index = textIndex();
    const ranges = (saved?.anchors || []).map((a) => rangeFor(a.quote, index, a.prefix, a.suffix)).filter(Boolean);
    if (ranges.length) CSS.highlights.set("aha-saved", new Highlight(...ranges));
    else CSS.highlights.delete("aha-saved");
    repaint.ranges = ranges;
    return ranges.length;
  }
  if (!IS_PDF) repaint();

  // ---- 5. is this a paper? Told from the page itself, with no model call --
  function pageKind() {
    const meta = (name) => document.querySelector(`meta[name="${name}" i]`);
    if (/(^|\.)arxiv\.org$|(^|\.)ar5iv\./.test(location.hostname) || /^https?:\/\/([a-z]+\.)?arxiv\.org\//.test(DOC_URL)) return { paper: true, why: "arXiv" };
    if (READER) return { paper: true, why: "PDF" };
    if (meta("citation_title") || meta("citation_doi") || /(^|\.)doi\.org$/.test(location.hostname) || /\/doi\/(abs\/|full\/|pdf\/)?10\.\d{4,}/.test(DOC_URL)) return { paper: true, why: "journal" };
    const headed = (words) => [...document.querySelectorAll("h1, h2, h3, h4, h5, h6")].some((h) => words.test(h.textContent));
    const references = headed(/^\s*(\d+\.?\s*)?(references|bibliography|works cited)\s*$/i);
    const abstract = headed(/^\s*abstract\s*$/i) || document.querySelector(".abstract, #abstract, .ltx_abstract");
    if (references && abstract) return { paper: true, why: "" };
    return { paper: false, why: "" };
  }

  // ---- 6. the chips and the answer under the line (pop.js) ----------------
  const page = () => ({ url: DOC_URL, title: READER?.title || pageTitle(), sections: READER ? READER.sections() : pageSections() });
  const chips = IS_PDF || !window.AHA_POP
    ? null
    : window.AHA_POP({
      selection: currentSelection,
      page,
      mode: () => (pageKind().paper ? "paper" : "web"),
      goThere: (card) => goTo(card.quote),
      follow: (card, asked) =>
        chrome.runtime.sendMessage({
          type: "follow",
          card,
          tabId: READER?.tabId ?? null,
          from: { url: DOC_URL, title: page().title, quote: asked.highlight.text, anchor: asked.anchor },
        }).catch(() => {}),
      saved: () => repaint(),
      // For the rail at the window's edge: where a quote from this page sits, and where the saved marks are.
      where: (card) => {
        const box = rangeFor(card.quote)?.getBoundingClientRect();
        return box && (box.width || box.height) ? box.top + scrollY : null;
      },
      marks: () => (repaint.ranges || []).map((r) => r.getBoundingClientRect().top + scrollY),
    });

  chrome.runtime.onMessage.addListener((message, _sender, reply) => {
    // A message for one tab's reader page arrives at every AHA page: answer only our own.
    if (message.forTab != null && (!READER || message.forTab !== READER.tabId)) return;
    if (message.type === "what") {
      reply({ pdf: IS_PDF, kind: pageKind() });
    } else if (message.type === "get-page") {
      if (IS_PDF) return reply({ pdf: true, url: DOC_URL });
      reply({ url: DOC_URL, title: READER?.title || pageTitle(), sections: READER ? READER.sections() : pageSections(), selection: currentSelection(), kind: pageKind() });
    } else if (message.type === "go-to") {
      reply({ found: goTo(message.quote), pdf: IS_PDF });
    } else if (message.type === "show-chips") {
      chips?.showChips();
    } else if (message.type === "repaint") {
      repaint().then((painted) => reply({ painted }));
      return true; // reply comes later
    }
  });
})();
