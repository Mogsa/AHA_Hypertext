// The two chips and the answer under the line.
//
// Select words and two small chips appear at the end of the selection:
//   in  (push in)  finds where the text itself explains them, or says it does not;
//   out (pop out)  finds checked quotes from outside sources.
// The answer opens under the line: one quote and one line saying where it is
// from. Pressing the same chip again (or Stretch) zooms out one level at a time,
// from the quote to its paragraph to its section; Fold goes back one level.
// An outside answer has Follow, which opens the source in the side panel.
//
// Shared by web pages (content.js), AHA's PDF reader, and the side panel's
// reader view. Each caller says how to read its page and what Go there and
// Follow mean there:
//
//   AHA_POP({
//     selection(): {text, prefix, suffix, cited} | null   the highlight, read the caller's way
//     page(): Promise<{url, title, sections}> | null
//     mode(): "paper" | "web"
//     goThere(card): Promise<boolean> | boolean
//     follow(card, asked): void      asked = {anchor, highlight, page}
//     saved(): void                  a highlight or link was saved; repaint the marks
//   })
(() => {
  if (window.AHA_POP) return;

  const fold = (ch) => {
    if (/\s/.test(ch)) return " ";
    if ("‘’‚‛".includes(ch)) return "'";
    if ("“”„".includes(ch)) return '"';
    if ("‐‑‒–—−".includes(ch)) return "-";
    return ch;
  };
  const folded = (s) => [...(s || "")].map(fold).join("");

  // Where `quote` sits in `text`: [start, end), or null. Quote marks, dashes and
  // spacing may differ between the two, as they do on the server.
  function locate(text, quote) {
    const at = text.indexOf(quote);
    if (at >= 0) return [at, at + quote.length];
    const t = folded(text), q = folded(quote).replace(/ +/g, " ").trim();
    const i = t.indexOf(q);
    if (i >= 0) return [i, i + q.length];
    const head = q.slice(0, 40);
    const j = head.length >= 20 ? t.indexOf(head) : -1;
    return j >= 0 ? [j, Math.min(t.length, j + q.length)] : null;
  }

  // The views of a card from near to far: the quote, its paragraph, its section.
  function levels(card) {
    const out = [card.quote];
    const section = (card.section_text || "").trim();
    if (!section || !locate(section, card.quote)) return out;
    const paragraph = section.split(/\n\s*\n/).find((p) => locate(p, card.quote));
    if (paragraph && paragraph.trim().length > card.quote.length + 20) out.push(paragraph.trim());
    if (section.length > out[out.length - 1].length + 20) out.push(section);
    return out;
  }

  const css = () =>
    location.protocol === "chrome-extension:"
      ? Promise.all(["tokens.css", "pop.css"].map((f) => fetch(chrome.runtime.getURL(f)).then((r) => r.text()))).then((t) => t.join("\n"))
      : chrome.runtime.sendMessage({ type: "pop-css" }).then((r) => r?.css || "");

  window.AHA_POP = function attach(opts) {
    const host = document.createElement("aha-pop");
    host.style.cssText = "all: initial; position: absolute; top: 0; left: 0; width: 0; height: 0; z-index: 2147483647;";
    const root = host.attachShadow({ mode: "open" });
    const style = document.createElement("style");
    css().then((text) => { style.textContent = text.replace(/:root\b/g, ":host"); }).catch(() => {});
    const chips = el("div", "chips");
    chips.hidden = true;
    const inChip = el("button", "chip in", "in");
    const outChip = el("button", "chip out", "out");
    inChip.title = "Push in: where does this text explain it?";
    outChip.title = "Pop out: what do other sources say?";
    chips.append(inChip, outChip);
    const pop = el("div", "pop");
    pop.hidden = true;
    pop.setAttribute("role", "dialog");
    root.append(style, chips, pop);
    document.documentElement.append(host); // outside <body>, so the page's text (and AHA's reading of it) never includes it

    let snap = null; // {highlight, rects}: the selection the chips belong to
    let state = null; // the open answer: {dir, snap, cards, at, level, anchor, question, status, message, port}

    // Keep the selection when a chip is pressed.
    chips.addEventListener("mousedown", (e) => e.preventDefault());
    inChip.addEventListener("click", () => ask("in"));
    outChip.addEventListener("click", () => ask("out"));

    // ---- the selection -------------------------------------------------------
    function inside(node) {
      for (let n = node; n; n = n.parentNode || n.host) if (n === host) return true;
      return false;
    }

    function noticeSelection() {
      const sel = getSelection();
      if (!sel || sel.isCollapsed || !sel.rangeCount) {
        if (!state) hideChips();
        return;
      }
      if (inside(sel.anchorNode)) return;
      const highlight = opts.selection();
      if (!highlight) return hideChips();
      const rects = [...sel.getRangeAt(0).getClientRects()].filter((r) => r.width || r.height);
      if (!rects.length) return;
      if (snap && state && snap.highlight.text === highlight.text && snap.highlight.prefix === highlight.prefix) return;
      close();
      snap = { highlight, rects: rects.map((r) => ({ left: r.left + scrollX, top: r.top + scrollY, right: r.right + scrollX, bottom: r.bottom + scrollY })) };
      placeChips();
    }

    let timer = null;
    const soon = () => { clearTimeout(timer); timer = setTimeout(noticeSelection, 120); };
    document.addEventListener("mouseup", (e) => { if (!inside(e.target)) soon(); });
    document.addEventListener("keyup", (e) => { if (e.shiftKey || e.key === "Shift") soon(); });
    document.addEventListener("selectionchange", () => { if (!state) soon(); });
    document.addEventListener("mousedown", (e) => { if (state && !inside(e.target)) { close(); hideChips(); } });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape" && (state || !chips.hidden)) { close(); hideChips(); } });

    function placeChips() {
      const last = snap.rects[snap.rects.length - 1];
      const wide = document.documentElement.clientWidth + scrollX;
      // Just above the end of the selection, so the line being read stays uncovered.
      let left = last.right - 8, top = last.top - 28;
      if (left + 84 > wide) left = Math.max(scrollX + 4, wide - 88);
      if (top < scrollY + 2) top = last.bottom + 4;
      chips.style.left = `${left}px`;
      chips.style.top = `${top}px`;
      scheme();
      chips.hidden = false;
      inChip.setAttribute("aria-pressed", "false");
      outChip.setAttribute("aria-pressed", "false");
    }

    function hideChips() {
      chips.hidden = true;
      snap = null;
    }

    // ---- asking --------------------------------------------------------------
    function ask(dir, question) {
      if (!snap) return;
      if (state && state.snap === snap && state.dir === dir && question == null && state.cards.length) return zoom(1);
      const keep = state && state.snap === snap ? state.question : "";
      close();
      state = { dir, snap, cards: [], at: 0, level: 0, anchor: null, question: question ?? keep, status: "loading", message: "", port: null };
      inChip.setAttribute("aria-pressed", String(dir === "in"));
      outChip.setAttribute("aria-pressed", String(dir === "out"));
      draw();
      run(state);
    }

    async function run(mine) {
      const page = await opts.page();
      if (mine !== state) return;
      if (!page?.sections?.length) return finish(mine, "error", "AHA cannot read the text of this page.");
      const port = chrome.runtime.connect({ name: "aha-ask" });
      mine.port = port;
      mine.page = page;
      port.onMessage.addListener((m) => {
        if (mine !== state) return;
        if (m.anchor != null) { mine.anchor = m.anchor; opts.saved?.(); }
        else if (m.card) { mine.cards.push(m.card); mine.status = "more"; draw(); }
        else if (m.error) finish(mine, "error", m.error);
        else if (m.done) finish(mine, mine.cards.length ? "done" : "none");
      });
      port.onDisconnect.addListener(() => { if (mine === state && (mine.status === "loading" || mine.status === "more")) finish(mine, mine.cards.length ? "done" : "none"); });
      port.postMessage({
        url: page.url, title: page.title, sections: page.sections,
        highlight: mine.snap.highlight, question: mine.question, mode: opts.mode?.() || "web", direction: mine.dir,
      });
    }

    function finish(mine, status, message = "") {
      mine.status = status;
      mine.message = message;
      try { mine.port?.disconnect(); } catch { /* already closed */ }
      draw();
    }

    function close() {
      if (state) try { state.port?.disconnect(); } catch { /* already closed */ }
      state = null;
      pop.hidden = true;
      pop.replaceChildren();
    }

    function zoom(by) {
      const card = state.cards[state.at];
      if (!card || card.group === "own") return;
      state.level = Math.max(0, Math.min(levels(card).length - 1, state.level + by));
      draw();
      pop.querySelector("mark")?.scrollIntoView({ block: "center" });
    }

    function saveLink(card, page) {
      if (state.anchor == null) return Promise.resolve();
      const to = card.group === "page"
        ? { url: page.url, title: page.title, quote: card.quote, section: card.section }
        : { url: card.url, title: card.source_title, quote: card.quote, section: card.section };
      return chrome.runtime.sendMessage({ type: "save-link", from: state.anchor, to, kind: card.group, pointer: card.pointer }).catch(() => null);
    }

    // ---- drawing -------------------------------------------------------------
    function draw() {
      if (!state) return;
      const s = state;
      pop.className = `pop ${s.dir}`;
      pop.dataset.status = s.status; // loading | more | done | none | error (read by the walk in browser_test/walk.py)
      pop.setAttribute("aria-label", s.dir === "in" ? "Where this text explains it" : "What other sources say");
      const body = el("div", "body");
      const foot = el("div", "foot");
      const card = s.cards[s.at];

      if (card && card.group === "own") {
        body.append(el("p", "label", "AHA's own words. No source had a checked quote, so check this."), el("p", "", card.pointer));
      } else if (card) {
        const views = levels(card);
        const level = Math.min(s.level, views.length - 1);
        const quote = el("p", level ? "quote zoomed" : "quote");
        const text = views[level];
        const at = level ? locate(text, card.quote) : null;
        if (at) quote.append(text.slice(0, at[0]), el("mark", "", text.slice(at[0], at[1])), text.slice(at[1]));
        else quote.textContent = text;
        if (card.pointer) quote.title = card.pointer;
        body.append(quote);

        const where = card.group === "page"
          ? ["In this text", card.section].filter(Boolean).join(" · ")
          : ["Out", card.source_title || hostOf(card.url)].filter(Boolean).join(" · ");
        const source = el("span", "source", where);
        if (card.pointer) source.title = card.pointer;
        if (card.cited) source.append(" · cited here");
        if (card.fit === "partial") source.append(" · ", el("span", "partial", "may only partly explain it"));
        foot.append(source);
        if (s.cards.length > 1 || s.status === "more") {
          const pager = el("span", "pager");
          const prev = el("button", "act", "‹");
          const next = el("button", "act", "›");
          prev.setAttribute("aria-label", "Previous answer");
          next.setAttribute("aria-label", "Next answer");
          prev.disabled = s.at === 0;
          next.disabled = s.at >= s.cards.length - 1;
          prev.onclick = () => { s.at--; s.level = 0; draw(); };
          next.onclick = () => { s.at++; s.level = 0; draw(); };
          pager.append(prev, el("span", "count", `${s.at + 1} of ${s.cards.length}`), next);
          foot.append(pager);
        }
        if (level > 0) foot.append(button("act fold", "Fold", () => zoom(-1)));
        if (level < views.length - 1) foot.append(button("act stretch", "Stretch", () => zoom(1)));
        if (card.group === "page") {
          foot.append(button("act go", "Go there", async () => {
            await saveLink(card, s.page);
            await opts.goThere(card);
            opts.saved?.();
          }));
        } else if (card.url) {
          foot.append(button("act go", "Follow", async () => {
            await saveLink(card, s.page);
            opts.follow(card, { anchor: s.anchor, highlight: s.snap.highlight, page: s.page });
            close();
            hideChips();
          }));
        }
      } else if (s.status === "loading") {
        body.append(el("p", "wait", s.dir === "in" ? "Looking in this text…" : "Looking outside this text…"));
      } else if (s.status === "none" && s.dir === "in") {
        body.append(el("p", "say", "Not in this text. The author does not explain this anywhere else here."));
        foot.append(button("act", "Look outside", () => ask("out")));
      } else if (s.status === "none") {
        body.append(el("p", "say", "Nothing outside this text explains it with a quote AHA could check."));
      } else if (s.status === "error") {
        body.append(el("p", "error", s.message || "Something went wrong."));
      }

      // The typed question: the reader's guess or question, out of the way until asked for.
      const form = el("form", "ask");
      const input = el("input");
      input.type = "text";
      input.maxLength = 300;
      input.placeholder = "Ask, or say what you guess it means";
      input.value = s.question;
      input.setAttribute("aria-label", "Your question or guess");
      form.append(input);
      form.hidden = !s.question && !s.asking;
      form.onsubmit = (e) => {
        e.preventDefault();
        if (input.value.trim()) ask(s.dir, input.value.trim());
      };
      if (form.hidden && s.status !== "loading") foot.append(button("act ask-open", "Ask", () => { s.asking = true; draw(); pop.querySelector("input")?.focus(); }));

      const x = button("close", "×", () => { close(); hideChips(); });
      x.setAttribute("aria-label", "Close");
      pop.replaceChildren(body, foot, form, x);
      if (!foot.children.length) foot.remove();
      place();
    }

    // Dark only where the page itself is drawn dark (or allows it): a dark box on a light page is jarring.
    const scheme = () => {
      host.style.colorScheme = /dark/.test(getComputedStyle(document.documentElement).colorScheme) ? "light dark" : "light";
    };

    function place() {
      scheme();
      const s = state;
      const width = Math.min(520, document.documentElement.clientWidth - 24);
      const lineBottom = Math.max(...s.snap.rects.map((r) => r.bottom));
      const first = s.snap.rects[0];
      const left = Math.max(scrollX + 12, Math.min(first.left, scrollX + document.documentElement.clientWidth - width - 12));
      pop.style.width = `${width}px`;
      pop.style.left = `${left}px`;
      pop.style.top = `${lineBottom + 8}px`;
      pop.hidden = false;
    }

    // The keyboard way in: show the chips for the current selection and focus "in".
    return {
      showChips() {
        noticeSelection();
        if (!chips.hidden) inChip.focus();
      },
    };
  };

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text != null) node.textContent = text;
    return node;
  }

  function button(className, text, onclick) {
    const b = el("button", className, text);
    b.type = "button";
    b.onclick = onclick;
    return b;
  }

  function hostOf(url) {
    try { return new URL(url).hostname.replace(/^www\./, ""); } catch { return ""; }
  }
})();
