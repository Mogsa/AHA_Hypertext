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
// Ideas taken from other tools (docs/steal.md has the sources and pictures):
//   - Apple's Look Up: the asked words stay marked in the direction's colour,
//     and the answer has a small notch pointing at them.
//   - Apple's Look Up again: once the answer is open, the in/out pill moves into
//     its first line, so switching direction happens where the eyes already are.
//   - ScholarPhi and Chrome's find bar: every place this text explains it is a
//     tick on a thin rail at the window's right edge, with the reader's saved
//     marks beside them, the way Hypothesis shows annotations off screen.
//   - Linear and Superhuman: single keys. I and O ask, Enter does the filled
//     action, S stretches, the arrow keys page, Escape closes.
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
//     where?(card): number | null    where a card from this text sits, as a page y (for the rail)
//     marks?(): number[]             the page y of each mark the reader saved here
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
    inChip.title = "Push in (I): where does this text explain it?";
    outChip.title = "Pop out (O): what do other sources say?";
    chips.append(inChip, outChip);
    const pop = el("div", "pop");
    pop.hidden = true;
    pop.setAttribute("role", "dialog");
    const rail = el("div", "rail");
    rail.hidden = true;
    rail.setAttribute("aria-label", "Where this text explains it");
    root.append(style, chips, pop, rail);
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
      snap = {
        highlight,
        range: sel.getRangeAt(0).cloneRange(),
        rects: rects.map((r) => ({ left: r.left + scrollX, top: r.top + scrollY, right: r.right + scrollX, bottom: r.bottom + scrollY })),
        column: column(sel.getRangeAt(0)),
      };
      placeChips();
    }

    let timer = null;
    const soon = () => { clearTimeout(timer); timer = setTimeout(noticeSelection, 120); };
    document.addEventListener("mouseup", (e) => { if (!inside(e.target)) soon(); });
    document.addEventListener("keyup", (e) => { if (e.shiftKey || e.key === "Shift") soon(); });
    document.addEventListener("selectionchange", () => { if (!state) soon(); });
    document.addEventListener("mousedown", (e) => { if (state && !inside(e.target)) { close(); hideChips(); } });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape" && (state || !chips.hidden)) { close(); hideChips(); } });
    document.addEventListener("keydown", keys);
    addEventListener("resize", () => { if (state) drawRail(); });

    // The reading column the selection sits in: the nearest block wide enough to
    // read in. The answer lines up with it, the way a footnote lines up with its text.
    function column(range) {
      let node = range.startContainer;
      if (node.nodeType !== 1) node = node.parentElement;
      for (let n = node; n && n !== document.documentElement; n = n.parentElement) {
        const style = getComputedStyle(n);
        if (style.display.startsWith("inline") || style.display === "contents") continue;
        const r = n.getBoundingClientRect();
        if (r.width >= 300 || n === document.body) {
          const pad = parseFloat(style.paddingLeft) || 0;
          const size = Math.min(19, Math.max(15, parseFloat(getComputedStyle(node).fontSize) || 16));
          return { left: r.left + pad + scrollX, width: r.width - pad - (parseFloat(style.paddingRight) || 0), size };
        }
      }
      return null;
    }

    function placeChips() {
      const last = snap.rects[snap.rects.length - 1];
      const first = snap.rects[0];
      const wide = document.documentElement.clientWidth + scrollX;
      chips.hidden = false;
      scheme();
      const w = chips.offsetWidth || 104, h = chips.offsetHeight || 28;
      // Just above the end of the selection, so the line being read stays uncovered.
      let left = last.right - 4, top = last.top - h - 6;
      if (top < scrollY + 2) {
        // No room above: beside the selection, on its own line, never over the answer below.
        top = last.top + (last.bottom - last.top - h) / 2;
        left = last.right + 6;
        if (left + w > wide - 4) left = first.left - w - 6;
      }
      left = Math.max(scrollX + 4, Math.min(left, wide - w - 4));
      chips.style.left = `${left}px`;
      chips.style.top = `${top}px`;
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
      hold(snap.range, dir);
      draw();
      run(state);
    }

    // The asked words stay marked in the direction's colour while the answer is
    // open (Apple's Look Up turns the word yellow), and the blue selection goes,
    // so nothing else on the page looks chosen.
    const canHold = () => Boolean(window.CSS?.highlights && window.Highlight);
    function hold(range, dir) {
      if (!canHold() || !range) return;
      CSS.highlights.delete(dir === "in" ? "aha-asked-out" : "aha-asked-in");
      CSS.highlights.set(`aha-asked-${dir}`, new Highlight(range));
      getSelection()?.removeAllRanges();
    }
    function letGo() {
      if (!canHold()) return;
      CSS.highlights.delete("aha-asked-in");
      CSS.highlights.delete("aha-asked-out");
    }

    // ---- keys (Linear, Superhuman): one letter each, never while typing ------
    function typing(target) {
      for (let n = target; n; n = n.parentNode || n.host) {
        if (n.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(n.nodeName || "")) return true;
      }
      return false;
    }
    function keys(e) {
      if (e.metaKey || e.ctrlKey || e.altKey || e.defaultPrevented) return;
      const path = e.composedPath?.()[0] || e.target;
      if (typing(path)) return;
      const open = state && !pop.hidden;
      if (!snap || (chips.hidden && !open)) return;
      const key = e.key.toLowerCase();
      const press = (b) => { if (b && !b.disabled) { e.preventDefault(); b.click(); } };
      if (key === "i") press(inChip);
      else if (key === "o") press(outChip);
      else if (!open) return;
      else if (e.key === "Enter") press(pop.querySelector(".go"));
      else if (key === "s") press(pop.querySelector(".stretch"));
      else if (key === "f") press(pop.querySelector(".fold"));
      else if (e.key === "ArrowRight") press(pop.querySelector(".pager .next"));
      else if (e.key === "ArrowLeft") press(pop.querySelector(".pager .prev"));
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
      undock();
      pop.replaceChildren();
      rail.hidden = true;
      rail.replaceChildren();
      letGo();
    }

    // The pill lives at the selection until an answer opens, then moves into the
    // answer's first line (Apple's Look Up keeps its Dictionary / Wikipedia
    // switch inside the panel), so there is one object on the page, not two.
    function dock(head) {
      chips.classList.add("docked");
      chips.hidden = false;
      chips.style.left = chips.style.top = "";
      head.prepend(chips);
    }
    function undock() {
      if (!chips.classList.contains("docked")) return;
      chips.classList.remove("docked");
      root.insertBefore(chips, pop);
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
      const head = el("div", "head");
      const body = el("div", "body");
      const foot = el("div", "foot");
      const card = s.cards[s.at];
      const dir = (text) => el("span", "dir", text);

      if (card && card.group === "own") {
        head.append(el("span", "source", "AHA's own words. No source had a checked quote, so check this."));
        body.append(el("p", "own", card.pointer)); // unchecked words never look like a quote (DESIGN rule 8)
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

        const from = card.group === "page" ? card.section : card.source_title || hostOf(card.url);
        const source = el("span", "source");
        source.append(dir(card.group === "page" ? "In this text" : "Out"));
        if (from) source.append(el("span", "sep", " · "), from);
        if (card.pointer) source.title = card.pointer;
        if (card.cited) source.append(" · cited here");
        if (card.fit === "partial") source.append(" · ", el("span", "partial", "may only partly explain it"));
        head.append(source);
        if (s.cards.length > 1 || s.status === "more") {
          const pager = el("span", "pager");
          const prev = el("button", "act prev", "‹");
          const next = el("button", "act next", "›");
          prev.setAttribute("aria-label", "Previous answer (left arrow)");
          next.setAttribute("aria-label", "Next answer (right arrow)");
          prev.disabled = s.at === 0;
          next.disabled = s.at >= s.cards.length - 1;
          prev.onclick = () => { s.at--; s.level = 0; draw(); };
          next.onclick = () => { s.at++; s.level = 0; draw(); };
          pager.append(prev, el("span", "count", `${s.at + 1} of ${s.cards.length}`), next);
          head.append(pager);
        }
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
        if (level > 0) foot.append(button("act fold", "Fold", () => zoom(-1)));
        if (level < views.length - 1) foot.append(button("act stretch", "Stretch", () => zoom(1)));
      } else {
        const source = el("span", "source");
        source.append(dir(s.dir === "in" ? "In this text" : "Out"));
        head.append(source);
        if (s.status === "loading") {
          source.append(el("span", "wait", s.dir === "in" ? " · Looking in this text…" : " · Looking outside this text…"));
          const bars = el("div", "skeleton");
          bars.append(el("i"), el("i"));
          body.append(bars);
        } else if (s.status === "none" && s.dir === "in") {
          body.append(el("p", "say", "Not in this text. The author does not explain this anywhere else here."));
          foot.append(button("act go", "Look outside", () => ask("out")));
        } else if (s.status === "none") {
          body.append(el("p", "say", "Nothing outside this text explains it with a quote AHA could check."));
        } else if (s.status === "error") {
          body.append(el("p", "error", s.message || "Something went wrong."));
        }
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
      x.setAttribute("aria-label", "Close (Escape)");
      head.append(x);
      const go = foot.querySelector(".go");
      if (go) { go.title = "Enter"; go.append(el("kbd", "", "↵")); }
      foot.querySelector(".stretch")?.setAttribute("title", "S");
      foot.querySelector(".fold")?.setAttribute("title", "F");
      undock();
      pop.replaceChildren(head, body, foot, form);
      dock(head);
      if (!foot.children.length) foot.remove();
      place();
      drawRail();
    }

    // ---- the rail: every place this text explains it, and the reader's marks --
    // A thin strip at the window's right edge, like the ticks Chrome's find bar
    // draws in the scrollbar. Teal ticks are the places push in found (the one
    // shown is longer); grey is where the reader asked; amber are saved marks.
    function drawRail() {
      rail.replaceChildren();
      const s = state;
      rail.hidden = true;
      if (s?.dir !== "in" || !opts.where) return;
      const total = Math.max(document.documentElement.scrollHeight, 1);
      const tall = innerHeight;
      const y = (pageY) => `${Math.round(Math.max(0, Math.min(1, pageY / total)) * (tall - 8)) + 4}px`;
      const places = s.cards.map((card, i) => [i, card.group === "page" ? opts.where(card) : null]).filter(([, at]) => at != null);
      if (!places.length) return;
      for (const at of opts.marks?.() || []) {
        const mark = el("i", "tick mark");
        mark.style.top = y(at);
        rail.append(mark);
      }
      const here = el("i", "tick here");
      here.style.top = y(s.snap.rects[0].top);
      rail.append(here);
      for (const [i, at] of places) {
        const tick = el("button", i === s.at ? "tick place now" : "tick place");
        tick.style.top = y(at);
        tick.title = `${i + 1} of ${s.cards.length}: ${(s.cards[i].section || "").trim() || "this text"}`;
        tick.setAttribute("aria-label", tick.title);
        tick.onmousedown = (e) => e.preventDefault();
        tick.onclick = () => { s.at = i; s.level = 0; draw(); };
        rail.append(tick);
      }
      rail.hidden = false;
    }

    // Dark only where the page itself is drawn dark (or allows it): a dark box on a light page is jarring.
    const scheme = () => {
      host.style.colorScheme = /dark/.test(getComputedStyle(document.documentElement).colorScheme) ? "light dark" : "light";
    };

    function place() {
      scheme();
      const s = state;
      const view = document.documentElement.clientWidth;
      const col = s.snap.column;
      const width = Math.min(560, view - 24, Math.max(320, col ? col.width : 520));
      const lineBottom = Math.max(...s.snap.rects.map((r) => r.bottom));
      const first = s.snap.rects[0];
      // Line up with the reading column, the way a footnote lines up with its text.
      let left = col ? col.left : first.left;
      left = Math.max(scrollX + 12, Math.min(left, scrollX + view - width - 12));
      pop.style.width = `${width}px`;
      pop.style.setProperty("--quote-size", `${col?.size || 16}px`); // the quote reads at the page's own size
      pop.style.left = `${left}px`;
      pop.style.top = `${lineBottom + 10}px`;
      // The notch points at the asked words on the line just above (Apple's popovers, Wikipedia's previews).
      const last = s.snap.rects.filter((r) => r.bottom === lineBottom).pop() || first;
      const aim = (last.left + last.right) / 2 - left;
      pop.style.setProperty("--notch-x", `${Math.round(Math.max(16, Math.min(width - 28, aim - 6)))}px`);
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
