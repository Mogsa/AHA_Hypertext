// AHA's own PDF reader. Chrome's built-in viewer gives an extension no text to
// work with, so a PDF is opened here instead: pdf.js draws each page and lays
// its real text on top. The ordinary page script (content.js) then runs over
// that text, so Highlight, Go there, Follow and saved passages work as on any page.
import * as pdfjs from "./pdfjs/pdf.min.mjs";

const lib = chrome.runtime.getURL("pdfjs/");
pdfjs.GlobalWorkerOptions.workerSrc = lib + "pdf.worker.min.mjs";

const file = new URLSearchParams(location.search).get("file") || "";
const titleEl = document.getElementById("title");
const pagesEl = document.getElementById("pages");
const squash = (s) => s.replace(/\s+/g, " ").trim();

function fail(text) {
  titleEl.textContent = text;
  titleEl.classList.add("error");
}

async function main() {
  document.getElementById("original").href = file;
  if (!/^https?:\/\//.test(file)) return fail("AHA can only open PDFs that have a web address.");
  const tab = await chrome.tabs.getCurrent();

  let data;
  try {
    const response = await fetch(file, { credentials: "include" });
    if (!response.ok) return fail(`The PDF could not be downloaded (the site answered ${response.status}).`);
    data = await response.arrayBuffer();
  } catch {
    return fail("The PDF could not be downloaded.");
  }

  let pdf;
  try {
    pdf = await pdfjs.getDocument({ data, cMapUrl: lib + "cmaps/", cMapPacked: true, standardFontDataUrl: lib + "standard_fonts/", wasmUrl: lib + "wasm/" }).promise;
  } catch {
    return fail("This file could not be read as a PDF.");
  }
  const info = await pdf.getMetadata().catch(() => null);
  const name = decodeURIComponent(file.split(/[?#]/)[0].split("/").pop() || "PDF");
  const title = squash(info?.info?.Title || "") || name;
  document.title = title;
  titleEl.textContent = title;

  // Draw a page's picture only when it comes near the screen; its text is laid at once.
  const width = Math.min(920, document.documentElement.clientWidth - 32);
  const draw = new IntersectionObserver((seen) => {
    for (const entry of seen) {
      if (!entry.isIntersecting) continue;
      draw.unobserve(entry.target);
      entry.target.paint();
    }
  }, { rootMargin: "1500px 0px" });

  const layers = [];
  for (let number = 1; number <= pdf.numPages; number++) {
    const page = await pdf.getPage(number);
    const scale = width / page.getViewport({ scale: 1 }).width;
    const viewport = page.getViewport({ scale });
    const box = document.createElement("div");
    box.className = "page";
    box.id = `page=${number}`;
    box.style.cssText = `width:${viewport.width}px;height:${viewport.height}px;--scale-factor:${scale}`;
    const layer = document.createElement("div");
    layer.className = "textLayer";
    box.append(layer);
    pagesEl.append(box);
    box.paint = async () => {
      const canvas = document.createElement("canvas");
      const sharp = page.getViewport({ scale: scale * (window.devicePixelRatio || 1) });
      canvas.width = sharp.width;
      canvas.height = sharp.height;
      box.prepend(canvas);
      await page.render({ canvas, viewport: sharp }).promise.catch(() => {});
    };
    draw.observe(box);

    await new pdfjs.TextLayer({ textContentSource: await page.getTextContent(), container: layer, viewport }).render();
    // pdf.js ends a line with <br> and no space; add one so words on two lines stay two words.
    for (const br of layer.querySelectorAll("br")) br.before(" ");
    layers.push(layer);
  }

  window.AHA_READER = {
    url: file.split("#")[0],
    tabId: tab?.id ?? null,
    title,
    sections: () => layers
      .map((layer, i) => ({ heading: `Page ${i + 1}`, id: `page=${i + 1}`, text: squash(layer.textContent) }))
      .filter((s) => s.text),
  };
  // pop.js (the chips and the answer) first, then the page layer that uses it.
  for (const src of ["pop.js", "content.js"]) {
    const script = document.createElement("script");
    script.src = src;
    script.async = false; // in this order
    document.body.append(script);
  }
  document.body.dataset.ready = "yes";
  if (!layers.some((layer) => squash(layer.textContent))) fail(`${title}: this PDF has no text in it (it may be scanned pictures), so AHA cannot read it.`);
}

main();
