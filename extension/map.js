// The map: every page you highlighted on or followed a link to, the passages
// on each, and the links between passages. Click to go there.
const SERVER = "http://127.0.0.1:8765";
const canvas = document.getElementById("canvas"), lines = document.getElementById("lines"), hint = document.getElementById("hint");
const SVG = "http://www.w3.org/2000/svg";
let picked = null; // first passage of a shift-click pair

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}

// Column of each page: how many links it is from a page nothing links into.
function depths(pages, edges, pageOf) {
  const out = new Map(pages.map((p) => [p.url, new Set()]));
  const hasIncoming = new Set();
  for (const e of edges) {
    const from = pageOf.get(e.from_id), to = pageOf.get(e.to_id);
    if (from && to && from !== to) { out.get(from).add(to); hasIncoming.add(to); }
  }
  const depth = new Map();
  let frontier = pages.filter((p) => !hasIncoming.has(p.url)).map((p) => p.url);
  if (!frontier.length && pages.length) frontier = [pages[0].url];
  for (let d = 0; frontier.length; d++) {
    const next = [];
    for (const url of frontier) {
      if (depth.has(url)) continue;
      depth.set(url, d);
      next.push(...out.get(url));
    }
    frontier = next;
  }
  for (const p of pages) if (!depth.has(p.url)) depth.set(p.url, 0);
  return depth;
}

function drawLines(edges) {
  lines.replaceChildren();
  const box = canvas.getBoundingClientRect();
  for (const e of edges) {
    const a = document.querySelector(`[data-anchor="${e.from_id}"]`)?.getBoundingClientRect();
    const b = document.querySelector(`[data-anchor="${e.to_id}"]`)?.getBoundingClientRect();
    if (!a || !b) continue;
    const forward = b.left >= a.right;
    const x1 = (forward ? a.right : a.left) - box.left, y1 = a.top + a.height / 2 - box.top;
    const x2 = (forward ? b.left : b.left) - box.left, y2 = b.top + b.height / 2 - box.top;
    const bend = forward ? Math.max(40, (x2 - x1) / 2) : -40;
    const path = document.createElementNS(SVG, "path");
    path.setAttribute("d", `M ${x1} ${y1} C ${x1 + bend} ${y1}, ${x2 - Math.abs(bend)} ${y2}, ${x2} ${y2}`);
    if (e.kind === "manual") path.classList.add("manual");
    const title = document.createElementNS(SVG, "title");
    title.textContent = e.pointer || e.kind;
    path.append(title);
    lines.append(path);
  }
}

async function clickAnchor(event, anchor, node) {
  if (!event.shiftKey) return chrome.runtime.sendMessage({ type: "open-at", url: anchor.url, quote: anchor.quote });
  if (!picked) { picked = { anchor, node }; node.classList.add("picked"); return; }
  const first = picked;
  picked = null;
  first.node.classList.remove("picked");
  if (first.anchor.id === anchor.id) return;
  await fetch(`${SERVER}/api/link`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ from: first.anchor.id, to: anchor.id, kind: "manual" }),
  });
  load();
}

async function load() {
  let graph;
  try {
    graph = await (await fetch(`${SERVER}/api/graph`)).json();
  } catch {
    hint.textContent = "The AHA server is not running. Start it with: uv run python -m aha.server";
    hint.classList.add("error");
    return;
  }
  canvas.querySelectorAll(".column, .empty").forEach((n) => {
    n.remove();
  });
  if (!graph.pages.length) {
    canvas.append(el("p", "empty", "Nothing here yet. Highlight something on a page and press Find."));
    return drawLines([]);
  }
  const pageOf = new Map();
  for (const p of graph.pages) for (const a of p.anchors) pageOf.set(a.id, p.url);
  const depth = depths(graph.pages, graph.edges, pageOf);
  const columns = [];
  for (const page of graph.pages) {
    const d = depth.get(page.url);
    columns[d] ||= el("div", "column");
    const box = el("div", "page");
    const head = el("h2", "", page.title || page.url);
    head.append(el("small", "", new URL(page.url).hostname));
    head.onclick = () => chrome.runtime.sendMessage({ type: "open-at", url: page.url });
    box.append(head);
    for (const anchor of page.anchors) {
      const row = el("div", `anchor ${anchor.kind}`, anchor.quote);
      row.dataset.anchor = anchor.id;
      row.title = anchor.quote;
      row.onclick = (event) => clickAnchor(event, anchor, row);
      box.append(row);
    }
    columns[d].append(box);
  }
  for (const column of columns) if (column) canvas.append(column);
  drawLines(graph.edges);
  window.onresize = () => drawLines(graph.edges);
}

load();
