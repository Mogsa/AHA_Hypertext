"""Drive the real extension in Chrome against a stand-in server (no Claude, no internet).

    cd server && uv run --with playwright python ../browser_test/run.py

It checks the four moves end to end: Find draws quote cards, Stretch unfolds
the section, Go there flashes the passage, Follow opens the other page at the
passage and saves a link, Back returns, saved passages are repainted, and the
map shows both pages and the link.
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

from aha.find import Card  # noqa: E402
from aha.server import Handler  # noqa: E402

PAGES_PORT = 8799
A = f"http://127.0.0.1:{PAGES_PORT}/a.html"
B = f"http://127.0.0.1:{PAGES_PORT}/b.html"
DEFINITION = "SIGReg is a penalty that matches embeddings to an isotropic Gaussian."
OUTSIDE = "An isotropic Gaussian has the same variance in every direction."


GOOGLE = "Google says: it keeps embeddings **spread**."

SEEN = {}  # what the stand-in server was last sent, so the test can look at it


def fake_find(page, highlight):
    SEEN.update(title=page.title, text=page.text, highlight=highlight.text, prefix=highlight.prefix, question=highlight.question, mode=highlight.mode)
    if highlight.question:
        yield Card("answer", "", "A short answer in AHA's own words.")
        yield Card(
            "google",
            "",
            GOOGLE,
            extra={"chip": "<a href='https://www.google.com/search?q=gaussian'>gaussian</a>", "links": [{"url": "https://example.org/g", "title": "Example"}]},
        )
    section = page.section_containing(DEFINITION)
    if section is None:
        return
    yield Card("page", DEFINITION, "where the paper defines it", page.title, section.heading, section.text, page.url)
    cited = any(c["url"].startswith(B) and "isotropic Gaussians" in c["text"] for c in highlight.cited)
    yield Card(
        "elsewhere",
        OUTSIDE,
        "background on the Gaussian part",
        "127.0.0.1: Page B",
        "Shape",
        f"Intro words. {OUTSIDE} More words.",
        B + "#shape",
        source_kind="web page",
        cited=cited,
        fit="partial",
    )


def make_pdf(path):
    """A two-page PDF: the definition is split over two lines, as PDFs do."""
    from reportlab.pdfgen import canvas

    c = canvas.Canvas(str(path))
    c.setTitle("A small paper")
    for y, line in [
        (760, "A small paper about SIGReg."),
        (730, "SIGReg is a penalty that matches embeddings"),
        (714, "to an isotropic Gaussian. It is cheap to compute."),
    ]:
        c.drawString(72, y, line)
    c.showPage()
    c.drawString(72, 760, "Second page. " + OUTSIDE)
    c.showPage()
    c.save()


def until(page, expression, timeout=10.0):
    """Wait for a JS expression to be true. (Extension pages forbid Playwright's own wait_for_function.)"""
    import time

    end = time.time() + timeout
    while time.time() < end:
        if page.evaluate(expression):
            return True
        time.sleep(0.2)
    return False


FLASH = "CSS.highlights.has('aha-flash') ? [...CSS.highlights.get('aha-flash')][0].toString().replace(/\\s+/g, ' ').trim() : ''"


def serve(handler, port):
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def check(name, ok):
    print(("PASS  " if ok else "FAIL  ") + name)
    if not ok:
        check.failed += 1


check.failed = 0


def main():
    Handler.find = staticmethod(fake_find)
    Handler.log_message = lambda *a: None
    serve(Handler, 8765)
    quiet = type("Q", (http.server.SimpleHTTPRequestHandler,), {"log_message": lambda *a: None})
    serve(functools.partial(quiet, directory=str(Path(__file__).parent / "pages")), PAGES_PORT)

    make_pdf(Path(__file__).parent / "pages" / "paper.pdf")
    PDF = f"http://127.0.0.1:{PAGES_PORT}/paper.pdf"

    ext = str(ROOT / "extension")
    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(
            tempfile.mkdtemp(),
            executable_path=os.environ.get("CHROME", "/usr/bin/google-chrome"),
            headless=False,
            args=["--headless=new", "--no-sandbox", f"--disable-extensions-except={ext}", f"--load-extension={ext}"],
        )
        worker = ctx.service_workers[0] if ctx.service_workers else ctx.wait_for_event("serviceworker")
        ext_id = worker.url.split("/")[2]

        page_a = ctx.new_page()
        page_a.goto(A)
        tab_a = worker.evaluate("async url => (await chrome.tabs.query({})).find(t => t.url === url).id", A)

        panel = ctx.new_page()
        panel.goto(f"chrome-extension://{ext_id}/sidepanel.html?tab={tab_a}")

        # Highlight "SIGReg" in the first paragraph of page A.
        page_a.bring_to_front()
        page_a.evaluate("""() => {
            const node = document.querySelector('#intro + p').firstChild;
            const at = node.data.indexOf('SIGReg');
            const r = document.createRange(); r.setStart(node, at); r.setEnd(node, at + 6);
            const s = getSelection(); s.removeAllRanges(); s.addRange(r);
        }""")
        panel.locator("#words", has_text="SIGReg").wait_for(timeout=5000)
        check("the panel shows the highlighted words", True)

        panel.click("#find")
        panel.locator("#count", has_text="1 of 2").wait_for(timeout=8000)
        on_screen = ".card:not([hidden])"
        check("only one card is on screen at a time", panel.locator(".card:visible").count() == 1)
        check(
            "the first card is 'In this page' with the exact quote",
            panel.inner_text("#where").lower() == "in this page" and panel.inner_text(f"{on_screen} .quote") == DEFINITION,
        )
        check("the quote comes before the model's line", panel.eval_on_selector(on_screen, "c => c.firstElementChild.className === 'quote'"))

        panel.click(f"{on_screen} button:text('Go there')")
        page_a.wait_for_function("CSS.highlights.has('aha-flash')", timeout=5000)
        flashed = page_a.evaluate("[...CSS.highlights.get('aha-flash')][0].toString()")
        check("Go there flashes the exact passage on the page", flashed == DEFINITION)
        page_a.wait_for_function("CSS.highlights.has('aha-saved') && CSS.highlights.get('aha-saved').size === 2", timeout=5000)
        check("the highlight and the passage it led to are underlined as saved", True)

        panel.click("#next")
        check(
            "the arrow brings the 'Elsewhere' card with the exact quote",
            panel.inner_text("#where").lower().startswith("elsewhere") and panel.inner_text(f"{on_screen} .quote") == OUTSIDE,
        )
        check("a source the page's author cited next to the highlight is named as such", panel.inner_text("#where").lower().endswith("cited by this page"))
        check("a quote that only half explains is marked", "may not explain" in panel.inner_text(f"{on_screen} .partial"))
        panel.click(f"{on_screen} button:text('Stretch')")
        check("Stretch unfolds the section with the quote marked", panel.inner_text(f"{on_screen} .stretch mark") == OUTSIDE)
        if os.environ.get("SHOT"):  # a picture of the panel at side-panel width, to look at
            panel.set_viewport_size({"width": 380, "height": 640})
            panel.screenshot(path=os.environ["SHOT"])
        panel.keyboard.press("ArrowLeft")
        panel.keyboard.press("ArrowRight")
        check("a stretched card is still stretched after paging away and back", panel.locator(f"{on_screen} .stretch").count() == 1)

        with ctx.expect_page() as opened:
            panel.click(f"{on_screen} button:text('Follow')")
        page_b = opened.value
        page_b.wait_for_function("CSS.highlights.has('aha-flash')", timeout=10000)
        check("Follow opens the other page and flashes the passage", page_b.evaluate("[...CSS.highlights.get('aha-flash')][0].toString()") == OUTSIDE)
        tab_b = worker.evaluate("async url => (await chrome.tabs.query({})).find(t => t.url.startsWith(url)).id", B)

        panel_b = ctx.new_page()
        panel_b.goto(f"chrome-extension://{ext_id}/sidepanel.html?tab={tab_b}")
        panel_b.wait_for_selector("#back:not([hidden])", timeout=5000)
        check("the Back bar names the page the reader came from", "Page A" in panel_b.inner_text("#back"))
        panel_b.locator("#group-backlinks summary", has_text="1 link arrives here").wait_for(timeout=5000)
        panel_b.click("#group-backlinks summary")
        check("the new page lists the link that arrives there", "SIGReg" in panel_b.inner_text("#group-backlinks .source"))
        panel_b.click("#back")
        page_a.wait_for_function("CSS.highlights.has('aha-flash') && [...CSS.highlights.get('aha-flash')][0].toString() === 'SIGReg'", timeout=5000)
        check("Back returns to the words the reader left", True)

        # A second step out (B to C): the trail names every page on the way.
        C = f"http://127.0.0.1:{PAGES_PORT}/c.html"
        tab_c = worker.evaluate(
            "a => openAt(a).then(r => r.tabId)",
            {"url": C, "quote": "Variance measures", "from": {"tabId": tab_b, "title": "Page B", "quote": "isotropic Gaussian"}},
        )
        panel_c = ctx.new_page()
        panel_c.goto(f"chrome-extension://{ext_id}/sidepanel.html?tab={tab_c}")
        panel_c.locator("#trail", has_text="2 steps from where you started").wait_for(timeout=5000)
        check("two steps out, the trail names both pages in order", panel_c.inner_text("#trail").startswith("Page A › Page B › here"))
        panel_c.click("#trail button:text('Page A')")
        page_a.wait_for_function("CSS.highlights.has('aha-flash') && [...CSS.highlights.get('aha-flash')][0].toString() === 'SIGReg'", timeout=5000)
        check("clicking a page in the trail returns to the words left there", True)

        page_b.reload()
        page_b.wait_for_function("CSS.highlights.has('aha-saved')", timeout=5000)
        check("a saved passage is underlined again after a reload", True)

        map_page = ctx.new_page()
        map_page.goto(f"chrome-extension://{ext_id}/map.html")
        map_page.wait_for_selector(".page", timeout=5000)
        check("the map shows both pages", map_page.locator(".page").count() == 2)  # C was opened, never linked
        check("the map shows the two followed links", map_page.locator("#lines path").count() == 2)
        check("the pages sit in separate columns, in the order followed", map_page.locator(".column").count() == 2)
        map_page.click(f".anchor:text('{DEFINITION[:30]}')")
        page_a.wait_for_function(f"CSS.highlights.has('aha-flash') && [...CSS.highlights.get('aha-flash')][0].toString() === {DEFINITION!r}", timeout=8000)
        check("clicking a passage in the map jumps to it on its page", True)

        first = map_page.locator(".anchor.quote").first
        last = map_page.locator(".anchor.quote").last
        first.click(modifiers=["Shift"])
        with map_page.expect_response("**/api/link"):
            last.click(modifiers=["Shift"])
        map_page.locator("#lines path.manual").wait_for(state="attached", timeout=5000)
        check("shift-clicking two passages draws a hand-made link", map_page.locator("#lines path").count() == 3)

        # ---- a phrase that appears twice: the saved words around it pick the right one
        D = f"http://127.0.0.1:{PAGES_PORT}/d.html"
        page_d = ctx.new_page()
        page_d.goto(D)
        tab_d = worker.evaluate("async url => (await chrome.tabs.query({})).find(t => t.url === url).id", D)
        panel_d = ctx.new_page()
        panel_d.goto(f"chrome-extension://{ext_id}/sidepanel.html?tab={tab_d}")
        page_d.bring_to_front()
        page_d.evaluate("""() => {
            const node = document.querySelector('#two').firstChild;
            const at = node.data.indexOf('the loss is small');
            const r = document.createRange(); r.setStart(node, at); r.setEnd(node, at + 17);
            const s = getSelection(); s.removeAllRanges(); s.addRange(r);
        }""")
        panel_d.locator("#words", has_text="the loss is small").wait_for(timeout=5000)
        panel_d.click("#find")
        page_d.wait_for_function("CSS.highlights.has('aha-saved')", timeout=5000)
        page_d.reload()
        page_d.wait_for_function("CSS.highlights.has('aha-saved')", timeout=5000)
        where = page_d.evaluate("[...CSS.highlights.get('aha-saved')].map(r => r.startContainer.parentElement.id).join()")
        check("a phrase that appears twice is underlined where the reader marked it, not at its first appearance", where == "two")

        # ---- a typed question, with nothing highlighted
        page_a.evaluate("getSelection().removeAllRanges()")
        panel_q = ctx.new_page()
        panel_q.goto(f"chrome-extension://{ext_id}/sidepanel.html?tab={tab_a}")
        check("with nothing highlighted and nothing typed, Find is off", panel_q.is_disabled("#find"))
        panel_q.fill("#question", "why match a Gaussian?")
        panel_q.press("#question", "Enter")
        panel_q.locator("#count", has_text="1 of 3").wait_for(timeout=8000)
        check("a typed question is sent on its own, with no highlight", SEEN["question"] == "why match a Gaussian?" and SEEN["highlight"] == "")
        check(
            "the quick answer comes first and is labelled as AHA's own words",
            panel_q.inner_text("#where").lower() == "quick answer" and "own words" in panel_q.inner_text(".card:not([hidden]) .own-label"),
        )
        panel_q.click("#next")
        check("the checked quotes follow it", panel_q.inner_text(".card:not([hidden]) .quote") == DEFINITION)
        check(
            "Google's answer sits in a box of its own, outside the cards",
            panel_q.locator("#google").is_visible() and panel_q.locator("#cards .card").count() == 3,
        )
        panel_q.click("#google summary")
        check(
            "Google's answer is shown word for word, with its links and its search chip",
            panel_q.inner_text("#google-text") == GOOGLE
            and panel_q.get_attribute("#google-links a", "href") == "https://example.org/g"
            and "google.com/search" in panel_q.get_attribute("#google-chip", "srcdoc"),
        )
        check("a page with no sign of being a paper is read as a web page", panel_q.inner_text("#mode") == "Web page" and SEEN["mode"] == "web")
        panel_q.click("#mode")
        panel_q.press("#question", "Enter")
        for _ in range(40):
            if SEEN["mode"] == "paper":
                break
            panel_q.wait_for_timeout(100)
        check("one click on the label switches to paper mode, and the server is told", panel_q.inner_text("#mode") == "Paper" and SEEN["mode"] == "paper")
        if os.environ.get("SHOT"):
            panel_q.set_viewport_size({"width": 380, "height": 760})
            panel_q.locator("#count", has_text="1 of 3").wait_for(timeout=8000)
            panel_q.click("#next")
            panel_q.mouse.move(200, 600)
            panel_q.wait_for_timeout(400)
            panel_q.screenshot(path=os.environ["SHOT"].replace(".png", "-question.png"))
            panel_q.emulate_media(color_scheme="dark")
            panel_q.wait_for_timeout(400)
            panel_q.screenshot(path=os.environ["SHOT"].replace(".png", "-dark.png"))
            panel_q.emulate_media(color_scheme="light")

        # ---- maths: a formula is one token of TeX, never loose glyphs
        M = f"http://127.0.0.1:{PAGES_PORT}/m.html"
        TEX = r"$f_{\bm{\theta}}:\mathbb{R}^{D}\rightarrow\mathbb{R}^{K}$"
        page_m = ctx.new_page()
        page_m.goto(M)
        tab_m = worker.evaluate("async url => (await chrome.tabs.query({})).find(t => t.url === url).id", M)
        panel_m = ctx.new_page()
        panel_m.goto(f"chrome-extension://{ext_id}/sidepanel.html?tab={tab_m}")
        page_m.bring_to_front()
        page_m.evaluate("""() => {
            const p = document.querySelector('#def');
            const first = p.firstChild, glyph = document.querySelector('#m1 mi').firstChild;
            const r = document.createRange();
            r.setStart(first, first.data.indexOf('mapping'));   // from the word "mapping" ...
            r.setEnd(glyph, glyph.data.length);                 // ... to the middle of the formula
            const s = getSelection(); s.removeAllRanges(); s.addRange(r);
        }""")
        panel_m.locator("#words", has_text="mathbb").wait_for(timeout=5000)
        check("a selection that touches a formula takes the whole formula, as TeX", panel_m.inner_text("#words") == "mapping as " + TEX)
        panel_m.click("#find")
        page_m.wait_for_function("CSS.highlights.has('aha-saved')", timeout=5000)
        check(
            "the server is sent the formula as TeX, not one glyph per line",
            f"We denote the mapping as {TEX} with $K$ the dimension of the embedding." in SEEN["text"] and "𝑓" not in SEEN["text"],
        )
        check("the words before the highlight are read the same way", SEEN["prefix"].endswith("We denote the ") and SEEN["highlight"] == "mapping as " + TEX)
        check("the paper's real title is used, not the tab's", SEEN["title"] == "A maths paper")
        page_m.reload()
        page_m.wait_for_function("CSS.highlights.has('aha-saved')", timeout=5000)
        covered = page_m.evaluate(
            "(() => { const r = [...CSS.highlights.get('aha-saved')][0]; return r.toString().startsWith('mapping as') && r.intersectsNode(document.querySelector('#m1')) && !r.intersectsNode(document.querySelector('#m2')); })()"
        )
        check("a highlight with a formula in it is underlined again after a reload", covered)
        found = worker.evaluate(
            "([id, q]) => chrome.tabs.sendMessage(id, {type: 'go-to', quote: q}).then(r => r.found)",
            [tab_m, f"We denote the mapping as {TEX} with $K$ the dimension"],
        )
        check(
            "a quote with formulas in it can be found and flashed on the page",
            found and page_m.evaluate("[...CSS.highlights.get('aha-flash')][0].intersectsNode(document.querySelector('#m2'))"),
        )

        # ---- PDFs: AHA's own reader ------------------------------------------------
        reader = ctx.new_page()
        reader.goto(f"chrome-extension://{ext_id}/reader.html?file={PDF}")
        check(
            "the reader opens a PDF and lays its text on the page",
            until(reader, "document.body.dataset.ready === 'yes' && document.querySelectorAll('.textLayer span').length > 3"),
        )
        check("the reader shows the PDF's own title", reader.title() == "A small paper")
        tab_r = worker.evaluate("async () => (await chrome.tabs.query({})).find(t => t.url.includes('reader.html')).id")
        panel_r = ctx.new_page()
        panel_r.goto(f"chrome-extension://{ext_id}/sidepanel.html?tab={tab_r}")
        reader.bring_to_front()
        reader.evaluate("""() => {
            const span = [...document.querySelectorAll('.textLayer span')].find(s => s.textContent.includes('about SIGReg'));
            const node = span.firstChild, at = node.data.indexOf('SIGReg');
            const r = document.createRange(); r.setStart(node, at); r.setEnd(node, at + 6);
            const s = getSelection(); s.removeAllRanges(); s.addRange(r);
        }""")
        panel_r.locator("#words", has_text="SIGReg").wait_for(timeout=5000)
        check("words highlighted in a PDF reach the panel", True)
        panel_r.click("#find")
        panel_r.locator("#count", has_text="1 of 2").wait_for(timeout=8000)
        check("Find reads the PDF's text, and finds a quote that runs over two lines", panel_r.inner_text(".card:not([hidden]) .quote") == DEFINITION)
        check("a PDF in the reader is read as a paper", panel_r.inner_text("#mode") == "Paper · PDF" and SEEN["mode"] == "paper")
        check("the card names the PDF page", "Page 1" in panel_r.inner_text(".card:not([hidden]) .source"))
        panel_r.click(".card:not([hidden]) button:text('Go there')")
        check("Go there flashes the passage in the PDF", until(reader, f"({FLASH}) === {DEFINITION!r}"))
        if os.environ.get("SHOT"):
            reader.screenshot(path=os.environ["SHOT"].replace(".png", "-pdf.png"))
        reader.reload()
        check(
            "passages saved in a PDF are underlined again after a reload",
            until(reader, "CSS.highlights.has('aha-saved') && CSS.highlights.get('aha-saved').size === 2"),
        )
        saved = worker.evaluate(
            "url => fetch('http://127.0.0.1:8765/api/graph?url=' + encodeURIComponent(url)).then(r => r.json()).then(g => g.anchors.length)", PDF
        )
        check("they are saved under the PDF's own address, not the reader's", saved == 2)

        reader.close()
        with ctx.expect_page() as opened:
            worker.evaluate("a => { openAt(a); }", {"url": PDF + "#page=2", "quote": OUTSIDE, "from": {"tabId": tab_a, "title": "Page A", "quote": "SIGReg"}})
        followed = opened.value
        check("following a link to a PDF opens it in the reader", "reader.html?file=" in followed.url)
        check("and lands on the passage, on its second page", until(followed, f"({FLASH}) === {OUTSIDE!r}", 15))

        # A PDF opened the ordinary way sits in Chrome's viewer; the panel offers the reader.
        plain = ctx.new_page()
        plain.goto(PDF)
        tab_p = worker.evaluate("async url => (await chrome.tabs.query({})).find(t => t.url === url).id", PDF)
        panel_p = ctx.new_page()
        panel_p.goto(f"chrome-extension://{ext_id}/sidepanel.html?tab={tab_p}")
        try:
            panel_p.locator("#open-pdf:not([hidden])").wait_for(timeout=5000)
            offered = True
        except Exception:
            offered = False
        check("on a PDF in Chrome's viewer the panel offers AHA's reader", offered)
        if offered:
            panel_p.click("#open-pdf")
            moved = False
            for _ in range(40):
                if "reader.html?file=" in worker.evaluate("id => chrome.tabs.get(id).then(t => t.url)", tab_p):
                    moved = True
                    break
                plain.wait_for_timeout(250)
            check("one click moves that tab into the reader", moved)
        ctx.close()

    print(f"\n{check.failed} failed")
    sys.exit(1 if check.failed else 0)


if __name__ == "__main__":
    main()
