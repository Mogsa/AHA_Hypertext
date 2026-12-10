"""Drive the in/out design in real Chrome against a stand-in server (no Claude, no internet).

    cd server && uv run --with playwright python ../browser_test/inout.py

Select words and two chips appear at the selection: "in" (push in) and "out"
(pop out). The answer opens under the line, one quote and one source line.
Pressing again zooms out one level; Fold goes back. Go there flashes the
passage. Follow opens the source in the side panel as a reader view at the
quote; further Follows stack as a breadcrumb; Back and the breadcrumb return.
"""

import functools
import http.server
import os
import sys
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "server"))
os.environ["AHA_DB"] = str(Path(tempfile.mkdtemp()) / "graph.sqlite")

from aha import web  # noqa: E402
from aha.find import Card  # noqa: E402
from aha.server import Handler  # noqa: E402

PAGES_PORT = 8799
PAGES = Path(__file__).parent / "pages"
A = f"http://127.0.0.1:{PAGES_PORT}/a.html"
B = f"http://127.0.0.1:{PAGES_PORT}/b.html"
C = f"http://127.0.0.1:{PAGES_PORT}/c.html"
DEFINITION = "SIGReg is a penalty that matches embeddings to an isotropic Gaussian."
OUTSIDE = "An isotropic Gaussian has the same variance in every direction."
FURTHER = "Variance measures how far values spread from their mean."

ASKED = []  # every request the stand-in server was sent, newest last


def fake_find(page, h):
    ASKED.append({"url": page.url, "text": h.text, "question": h.question, "direction": h.direction, "mode": h.mode})
    if h.direction == "in":
        section = page.section_containing(DEFINITION)
        if section and "SIGReg" in h.text:
            yield Card("page", DEFINITION, "where the paper defines it", page.title, section.heading, section.text, page.url)
        return  # anything else: not in this text
    if page.url.startswith(B):
        yield Card("elsewhere", FURTHER, "what variance is", "127.0.0.1: Page C", "Variance", FURTHER, C + "#variance", source_kind="web page")
        return
    yield Card("elsewhere", OUTSIDE, "background on the Gaussian part", "127.0.0.1: Page B", "Shape", f"Intro words. {OUTSIDE} More words.", B + "#shape")


def fake_read(url):
    """The reader view's page, read from the test pages the way the server reads any page."""
    name = url.split("#")[0].rsplit("/", 1)[-1]
    reader = web._Reader()
    reader.feed((PAGES / name).read_text())
    reader._flush()
    sections = [{"heading": s["heading"], "id": s["id"], "text": "\n\n".join(s["parts"])} for s in reader.sections if s["parts"]]
    return url.split("#")[0], reader.title, sections


def serve(handler, port):
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def check(name, ok):
    print(("PASS  " if ok else "FAIL  ") + name)
    if not ok:
        check.failed += 1


check.failed = 0

SELECT = """([selector, words]) => {
    const node = document.querySelector(selector).firstChild;
    const at = node.data.indexOf(words);
    const r = document.createRange(); r.setStart(node, at); r.setEnd(node, at + words.length);
    const s = getSelection(); s.removeAllRanges(); s.addRange(r);
    document.dispatchEvent(new MouseEvent('mouseup', {bubbles: true}));
    const b = r.getBoundingClientRect();
    return {top: b.top + scrollY, bottom: b.bottom + scrollY, right: b.right + scrollX};
}"""
FLASH = "CSS.highlights.has('aha-flash') ? [...CSS.highlights.get('aha-flash')][0].toString().replace(/\\s+/g, ' ').trim() : ''"


def select(page, selector, words):
    """Select words as a reader would, and give the chips a moment to move there."""
    where = page.evaluate(SELECT, [selector, words])
    page.wait_for_timeout(300)
    return where


def crumbs(panel):
    return " › ".join(panel.locator("#steps button").all_inner_texts())


def until(page, expression, timeout=10.0):
    import time

    end = time.time() + timeout
    while time.time() < end:
        if page.evaluate(expression):
            return True
        time.sleep(0.2)
    return False


def main():
    Handler.find = staticmethod(fake_find)
    Handler.read = staticmethod(fake_read)
    Handler.log_message = lambda *a: None
    serve(Handler, 8765)
    quiet = type("Q", (http.server.SimpleHTTPRequestHandler,), {"log_message": lambda *a: None})
    serve(functools.partial(quiet, directory=str(PAGES)), PAGES_PORT)

    ext = str(ROOT / "extension")
    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(
            tempfile.mkdtemp(),
            executable_path=os.environ.get("CHROME", "/usr/bin/google-chrome"),
            headless=False,
            args=["--headless=new", "--no-sandbox", f"--disable-extensions-except={ext}", f"--load-extension={ext}"],
            viewport={"width": 1100, "height": 800},
        )
        worker = ctx.service_workers[0] if ctx.service_workers else ctx.wait_for_event("serviceworker")
        ext_id = worker.url.split("/")[2]
        shots = os.environ.get("SHOTS")  # a folder for pictures of each state, to look at

        page_a = ctx.new_page()
        page_a.goto(A)
        tab_a = worker.evaluate("async url => (await chrome.tabs.query({})).find(t => t.url === url).id", A)

        # ---- push in ------------------------------------------------------------
        where = select(page_a, "#intro + p", "SIGReg")
        page_a.locator(".chip.in").wait_for(timeout=5000)
        check("selecting words shows two chips, in and out", page_a.locator(".chip.out").is_visible())
        chip = page_a.locator(".chip.in").bounding_box()
        check(
            "the chips sit at the end of the selection, just above the line",
            abs(chip["x"] - where["right"]) < 16 and chip["y"] + chip["height"] <= where["top"] + 4,
        )
        check("the page has no Find button and no panel to open first", page_a.locator("#find").count() == 0)

        page_a.click(".chip.in")
        page_a.locator(".pop .quote").wait_for(timeout=8000)
        check("push in asks the server for the text itself only", ASKED[-1]["direction"] == "in" and ASKED[-1]["text"] == "SIGReg")
        check("the answer is the author's own words, checked", page_a.inner_text(".pop .quote") == DEFINITION)
        check("one quote and one source line", page_a.locator(".pop .quote").count() == 1 and page_a.inner_text(".pop .source") == "In this text · Method")
        pop = page_a.locator(".pop").bounding_box()
        check("the answer opens under the line, not in a panel", where["bottom"] <= pop["y"] <= where["bottom"] + 24)
        check("push in has no Follow; it has Go there", page_a.locator(".pop button:text('Follow')").count() == 0)
        if shots:
            page_a.wait_for_timeout(400)
            page_a.screenshot(path=f"{shots}/1-push-in.png")

        page_a.click(".chip.in")
        check(
            "pressing in again zooms out to the paragraph, with the quote marked",
            "Some lead-in." in page_a.inner_text(".pop .quote") and page_a.inner_text(".pop .quote mark") == DEFINITION,
        )
        check("at the widest level there is no Stretch, only Fold", page_a.locator(".pop .stretch").count() == 0)
        page_a.click(".pop .fold")
        check("Fold goes back one level, to the quote", page_a.inner_text(".pop .quote") == DEFINITION)

        page_a.click(".pop button:text('Go there')")
        check("Go there flashes the passage on the page", until(page_a, f"({FLASH}) === {DEFINITION!r}"))
        check(
            "the highlight and the passage it led to are underlined as saved",
            until(page_a, "CSS.highlights.has('aha-saved') && CSS.highlights.get('aha-saved').size === 2"),
        )

        # ---- not in this text -------------------------------------------------------
        select(page_a, "#intro + p", "spread")
        page_a.locator(".chip.in").wait_for(timeout=5000)
        page_a.click(".chip.in")
        page_a.locator(".pop .say").wait_for(timeout=8000)
        check("push in says honestly when the text does not explain it", page_a.inner_text(".pop .say").startswith("Not in this text"))
        if shots:
            page_a.wait_for_timeout(400)
            page_a.screenshot(path=f"{shots}/2-not-in-text.png")
        page_a.keyboard.press("Escape")
        check("Escape closes the answer and the chips", page_a.locator(".pop").is_hidden() and page_a.locator(".chips").is_hidden())

        # ---- pop out, and the typed question --------------------------------------------------
        select(page_a, "#intro + p", "SIGReg")
        page_a.locator(".chip.out").wait_for(timeout=5000)
        page_a.click(".chip.out")
        page_a.locator(".pop .quote").wait_for(timeout=8000)
        check("pop out asks for outside sources only", ASKED[-1]["direction"] == "out")
        check("the answer is a checked quote from the other page", page_a.inner_text(".pop .quote") == OUTSIDE)
        check("its source line names the site", page_a.inner_text(".pop .source") == "Out · 127.0.0.1: Page B")
        check("the question box is out of the way until asked for", page_a.locator(".pop .ask").is_hidden())
        page_a.click(".pop .ask-open")
        page_a.fill(".pop .ask input", "is it a normal distribution?")
        page_a.press(".pop .ask input", "Enter")
        page_a.locator(".pop .quote").wait_for(timeout=8000)
        check("a typed question goes with the same direction", ASKED[-1]["question"] == "is it a normal distribution?" and ASKED[-1]["direction"] == "out")
        if shots:
            page_a.wait_for_timeout(400)
            page_a.screenshot(path=f"{shots}/3-pop-out.png")

        # ---- Follow opens the source in the side panel -------------------------------------------
        panel = ctx.new_page()
        panel.set_viewport_size({"width": 400, "height": 760})
        panel.goto(f"chrome-extension://{ext_id}/sidepanel.html?tab={tab_a}")
        check("before any Follow, the panel only says how to start", panel.locator("#home .hint").is_visible() and panel.locator("#reader").is_hidden())
        check("the panel has no Find button, question box or card carousel", panel.locator("#find, #question, #cards, #google").count() == 0)
        page_a.bring_to_front()
        page_a.click(".pop button:text('Follow')")
        panel.locator("#doc p").first.wait_for(timeout=8000)
        check("Follow opens the source in the panel as a reader view", panel.inner_text("#doc h1") == "Page B")
        check("at the quote, marked", until(panel, f"CSS.highlights.has('aha-here') && [...CSS.highlights.get('aha-here')][0].toString() === {OUTSIDE!r}"))
        check("the breadcrumb shows where you came from and where you are", crumbs(panel) == "Page A › Page B")
        check("Follow saved the link", until(page_a, "CSS.highlights.has('aha-saved') && CSS.highlights.get('aha-saved').size === 3"))
        if shots:
            panel.wait_for_timeout(400)
            panel.screenshot(path=f"{shots}/4-panel-reader.png")

        # ---- in and out inside the panel: a second step ---------------------------------------------
        panel.bring_to_front()
        select(panel, "#doc p", "same variance")
        panel.locator(".chip.out").wait_for(timeout=5000)
        panel.click(".chip.out")
        panel.locator(".pop .quote").wait_for(timeout=8000)
        check("the chips work inside a source in the panel too", panel.inner_text(".pop .quote") == FURTHER and ASKED[-1]["url"].startswith(B))
        panel.click(".pop button:text('Follow')")
        check(
            "a second Follow stacks a step",
            until(panel, "[...document.querySelectorAll('#steps button')].map(b => b.textContent).join(' › ') === 'Page A › Page B › Page C'"),
        )
        check(
            "and shows that source at its quote",
            until(panel, f"CSS.highlights.has('aha-here') && [...CSS.highlights.get('aha-here')][0].toString() === {FURTHER!r}"),
        )
        if shots:
            panel.wait_for_timeout(400)
            panel.screenshot(path=f"{shots}/5-two-steps.png")

        panel.click("#back")
        check("Back goes one step back", until(panel, "document.querySelector('#doc h1')?.textContent === 'Page B'"))
        panel.click("#steps button:text('Page C')")
        check("the breadcrumb goes forward again too", until(panel, "document.querySelector('#doc h1')?.textContent === 'Page C'"))

        # ---- Open original: the source becomes the page being read -------------------------------
        with ctx.expect_page() as opened:
            panel.click("#original")
        page_c = opened.value
        check("Open original opens the real page at the quote", until(page_c, f"({FLASH}) === {FURTHER!r}"))

        panel.click("#steps button:text('Page A')")
        check("the first breadcrumb returns to the words left on the page", until(page_a, f"({FLASH}) === 'SIGReg'"))
        check("and the panel goes back to its start", until(panel, "!document.querySelector('#home').hidden"))

        # ---- the graph, locally: on a page reached before, one line says how -------------------------
        page_b = ctx.new_page()
        page_b.goto(B)
        tab_b = worker.evaluate("async url => (await chrome.tabs.query({})).find(t => t.url === url).id", B)
        panel_b = ctx.new_page()
        panel_b.goto(f"chrome-extension://{ext_id}/sidepanel.html?tab={tab_b}")
        panel_b.locator(".came-line").first.wait_for(timeout=5000)
        check("a page you reached before says where you came from", panel_b.inner_text("#came") == "You came here from “SIGReg” in Page A")
        check("and your old marks there are underlined", until(page_b, "CSS.highlights.has('aha-saved')"))

        # ---- the PDF reader has the chips too ----------------------------------------------------------
        db = os.environ["AHA_DB"]
        from run import make_pdf  # the same small two-page PDF as the older browser test (importing it moves AHA_DB)

        os.environ["AHA_DB"] = db

        make_pdf(PAGES / "paper.pdf")
        reader = ctx.new_page()
        reader.goto(f"chrome-extension://{ext_id}/reader.html?file=http://127.0.0.1:{PAGES_PORT}/paper.pdf")
        until(reader, "document.body.dataset.ready === 'yes' && document.querySelectorAll('.textLayer span').length > 3")
        reader.evaluate("""() => {
            const span = [...document.querySelectorAll('.textLayer span')].find(s => s.textContent.includes('about SIGReg'));
            const node = span.firstChild, at = node.data.indexOf('SIGReg');
            const r = document.createRange(); r.setStart(node, at); r.setEnd(node, at + 6);
            const s = getSelection(); s.removeAllRanges(); s.addRange(r);
            document.dispatchEvent(new MouseEvent('mouseup', {bubbles: true}));
        }""")
        reader.locator(".chip.in").wait_for(timeout=5000)
        reader.click(".chip.in")
        reader.locator(".pop .quote").wait_for(timeout=8000)
        check(
            "in AHA's PDF reader, push in finds the definition across two lines",
            reader.inner_text(".pop .quote") == DEFINITION and ASKED[-1]["mode"] == "paper",
        )

        # ---- dark mode: the panel follows the system; on a light page the answer stays light ---------
        if shots:
            panel_b.emulate_media(color_scheme="dark")
            panel_b.wait_for_timeout(400)
            panel_b.screenshot(path=f"{shots}/6-panel-home-dark.png")
        ctx.close()

    print(f"\n{check.failed} failed")
    sys.exit(1 if check.failed else 0)


if __name__ == "__main__":
    main()
