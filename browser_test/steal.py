"""Before-and-after shots for the "steal the UI ideas" design round (docs/steal.md).

    cd server && uv run --with playwright --with pillow python ../browser_test/steal.py --ext ../extension --out /tmp/after
    cd server && uv run --with playwright --with pillow python ../browser_test/steal.py --ext /tmp/base/extension --out /tmp/before

Runs the given extension folder against a stand-in server with fixed answers on
browser_test/pages/long.html, and saves the same states each time, so two runs
(the branch before and after) can be laid side by side. It checks nothing; the
pass/fail checks stay in run.py and visual.py.
"""

from __future__ import annotations

import argparse
import functools
import http.server
import os
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
import sys  # noqa: E402

sys.path.insert(0, str(HERE))
import run as standin  # noqa: E402
import visual  # noqa: E402
from aha.find import Card  # noqa: E402
from aha.server import Handler  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

PAGE = f"http://127.0.0.1:{standin.PAGES_PORT}/long.html"
PLACES = [
    ("A memex is a device in which an individual stores all his books, records, and communications", "where Bush says what it is"),
    ("The essential feature of the memex is that it ties two items together.", "what makes it more than a library"),
    ("Wholly new forms of encyclopedias will appear, ready made with a mesh of associative trails running through them.", "what it would lead to"),
]


def find(page, highlight):
    words, way = highlight.text, highlight.direction
    if "memex" in words and way == "in":
        for quote, pointer in PLACES:
            section = page.section_containing(quote)
            yield Card("page", quote, pointer, page.title, section.heading, section.text, page.url)
    else:
        yield from visual.find(page, highlight)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--ext", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    Handler.find = staticmethod(find)
    Handler.read = staticmethod(visual.read)
    Handler.log_message = lambda *a: None
    standin.serve(Handler, 8765)
    quiet = type("Q", (http.server.SimpleHTTPRequestHandler,), {"log_message": lambda *a: None})
    standin.serve(functools.partial(quiet, directory=str(HERE / "pages")), standin.PAGES_PORT)

    ext = str(args.ext.resolve())
    status = "document.querySelector('aha-pop').shadowRoot.querySelector('.pop')?.dataset.status"
    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(
            tempfile.mkdtemp(),
            executable_path=os.environ.get("CHROME", "/usr/bin/google-chrome"),
            headless=False,
            args=[
                "--headless=new",
                "--no-sandbox",
                "--hide-scrollbars",
                "--font-render-hinting=none",
                f"--disable-extensions-except={ext}",
                f"--load-extension={ext}",
            ],
            reduced_motion="reduce",
            device_scale_factor=2,
        )
        if not ctx.service_workers:
            ctx.wait_for_event("serviceworker")
        page = ctx.new_page()
        page.set_viewport_size({"width": 1100, "height": 760})
        page.goto(PAGE)

        def shoot(name):
            time.sleep(0.4)
            page.screenshot(path=str(args.out / f"{name}.png"), animations="disabled", caret="hide")

        def ask(words, chip, ready="'done'"):
            visual.select(page, words)
            page.locator(f".chip.{chip}").first.click()
            standin.until(page, f"{status} === {ready}", 10)
            time.sleep(0.2)

        # A saved mark first, so the page has the reader's own underlines.
        ask("feature of the memex", "in")
        page.locator(".pop .go").click()  # Go there saves the highlight and the passage
        time.sleep(0.6)
        page.keyboard.press("Escape")
        page.evaluate("CSS.highlights.delete('aha-flash')")

        page.evaluate("scrollTo(0, 330)")
        visual.select(page, "memex will do")
        shoot("chips")
        ask("memex will do", "in")
        page.evaluate("scrollTo(0, 330)")
        shoot("in")
        nxt = page.locator(".pop .pager button").nth(1)
        nxt.click()
        shoot("in-second")
        page.keyboard.press("Escape")

        page.evaluate("scrollTo(0, 0)")
        ask("Mendel's concept of the laws of genetics", "out")
        shoot("out")
        page.keyboard.press("Escape")
        ctx.close()
    print(f"Shots in {args.out}")


if __name__ == "__main__":
    main()
