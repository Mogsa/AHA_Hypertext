"""A walk that checks itself: the real extension, the real server, real pages.

    cd server
    uv run --env-file .env --with playwright python ../browser_test/walk.py \
        --start https://arxiv.org/html/2511.08544 --phrase "isotropic Gaussian" --hops 3

It selects the phrase, presses "in" and then "out" on the chips, and at every
hop checks, with pass or fail per step:

  - the chips appear; each press came back, and how long the first answer took
  - every quote is word for word on the page it names (pages elsewhere are
    fetched again here, separately from the server's own check)
  - Go there lands on an in-text answer in the page
  - the highlight is painted again after a reload
  - Follow opens the source in the side panel at the quote
  - Open original lands on the quote in the real page; the breadcrumb names the
    page the reader came from, and the saved link arrives on the new page

Then it selects the words it landed on and goes again, --hops times, and last
checks that the map holds every page on the way.

This spends real Claude calls (two per hop: in and out). It uses a throwaway map, so
your own map is untouched; stop your own AHA server first, since both use
port 8765. --fake runs the same loop on the test pages with no Claude and no
internet, which is how the loop itself is tested.

Chrome: set CHROME to a Chrome or Chromium binary if the default is not found.
Add --show to watch it.
"""

import argparse
import datetime as dt
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ["AHA_DB"] = str(Path(tempfile.mkdtemp()) / "graph.sqlite")

from aha import find as finder  # noqa: E402
from aha import replay, usage, web
from aha.server import Handler  # noqa: E402
from aha.text import contains_quote  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

FLASH = "CSS.highlights.has('aha-flash') ? [...CSS.highlights.get('aha-flash')][0].toString() : ''"
MAC_CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


def squash(s):
    return " ".join((s or "").split())


# Select a phrase the way a reader would: its first visible appearance in the text, then let go
# of the mouse. window.find can stop on a hidden table of contents (arXiv's HTML has one) and
# leave an empty selection there, so it moves on to the next match, as a reader's eye would.
SELECT = """p => {
  const hidden = (n) => (n.nodeType === 1 ? n : n.parentElement)?.closest("nav, aside, footer, [hidden], [aria-hidden='true']");
  let ok = false;
  for (let i = 0; i < 20 && window.find(p, false, false, true); i++) {
    const sel = getSelection();
    if (sel.toString().trim() && !hidden(sel.anchorNode)) { ok = true; break; }
  }
  document.dispatchEvent(new MouseEvent("mouseup", {bubbles: true}));
  return ok && getSelection().toString();
}"""


# The first run of plain words in a quote: a formula is $TeX$ in a quote but drawn glyphs on the
# page, so the two can only be compared outside the formulas.
def words_only(quote: str) -> str:
    runs = [squash(r) for r in re.split(r"\$[^$]*\$", quote)]
    return next((r for r in runs if len(r.split()) >= 3), squash(quote))


class Report:
    def __init__(self):
        self.rows = []  # (hop, step, "PASS" | "FAIL" | "NOTE", detail)
        self.cards = []  # every Find's cards, for the judge (browser_test/judge.py)

    def add(self, hop, step, ok, detail=""):
        mark = "NOTE" if ok is None else "PASS" if ok else "FAIL"
        self.rows.append((hop, step, mark, detail))
        print(f"{mark}  hop {hop}: {step}" + (f"  ({detail})" if detail else ""), flush=True)

    @property
    def failed(self):
        return sum(1 for r in self.rows if r[2] == "FAIL")

    def markdown(self, title):
        lines = [
            f"# {title}",
            "",
            f"{self.failed} failed of {sum(1 for r in self.rows if r[2] != 'NOTE')} checks.",
            "",
            "| Hop | Step | Result | Detail |",
            "| --- | --- | --- | --- |",
        ]
        lines += [f"| {h} | {s} | {m} | {d.replace('|', '/')} |" for h, s, m, d in self.rows]
        return "\n".join(lines) + "\n"


def until(page, expression, timeout=10.0):
    end = time.time() + timeout
    while time.time() < end:
        try:
            value = page.evaluate(expression)
        except Exception:
            value = None  # the page is still loading
        if value:
            return value
        time.sleep(0.25)
    return None


def record_finds(real):
    """Wrap the server's find so the walk sees every card exactly as it was sent."""
    seen = {"cards": [], "page": None, "first": None, "started": None}

    def recording(page, highlight):
        seen.update(cards=[], page=page, first=None, started=time.time())
        for card in real(page, highlight):
            if seen["first"] is None:
                seen["first"] = time.time() - seen["started"]
            seen["cards"].append(card)
            yield card

    return recording, seen


def quote_is_on_its_page(card, page):
    """Word for word, by a check of the walk's own: elsewhere pages are fetched afresh."""
    if card.group == "page":
        return contains_quote(card.quote, page.text), "this page"
    try:
        _url, _title, sections = web.fetch_readable(card.url)
    except Exception as problem:  # noqa: BLE001
        return False, f"could not fetch {card.url}: {problem}"
    return contains_quote(card.quote, "\n".join(s["text"] for s in sections)), card.url


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--start", default="https://arxiv.org/html/2511.08544", help="the page to start on")
    ap.add_argument("--phrase", default="isotropic Gaussian", help="words on that page to highlight first")
    ap.add_argument("--question", default="", help="an optional typed question for the first Find")
    ap.add_argument("--hops", type=int, default=3)
    ap.add_argument("--wait", type=float, default=150, help="seconds to wait for one Find")
    ap.add_argument("--out", default="", help="write the report here as Markdown")
    ap.add_argument("--show", action="store_true", help="show the browser window")
    ap.add_argument("--fake", action="store_true", help="test pages and a stand-in server: no Claude, no internet")
    ap.add_argument("--har", default="", help="pin the pages: record them into this HAR file (AHA_REPLAY=record) or play them back from it (AHA_REPLAY=replay)")
    ap.add_argument("--first-card", type=float, default=2.5, help="seconds within which the first card must arrive")
    args = ap.parse_args()

    if args.fake:
        import functools
        import http.server

        import run as standin

        args.start, args.phrase, args.hops = standin.A, "SIGReg", min(args.hops, 2)

        class Quiet(http.server.SimpleHTTPRequestHandler):
            def log_message(self, *a):
                pass

        standin.serve(functools.partial(Quiet, directory=str(ROOT / "browser_test" / "pages")), standin.PAGES_PORT)
        web.is_public_url = lambda url: True  # the test pages live on this machine

        def real(page, highlight):  # the stand-in, plus a quote on the second page so hop 2 has one
            cards = list(standin.fake_find(page, highlight))
            section = page.section_containing(standin.OUTSIDE)
            if not cards and section:
                cards = [finder.Card("page", standin.OUTSIDE, "where it is said", page.title, section.heading, section.text, page.url)]
            yield from cards
    else:
        real = finder.find
    recording, seen = record_finds(real)
    Handler.find = staticmethod(recording)
    Handler.log_message = lambda *a: None
    import http.server as hs
    import threading

    try:
        srv = hs.ThreadingHTTPServer(("127.0.0.1", 8765), Handler)
    except OSError:
        sys.exit("Port 8765 is in use. Stop your own AHA server first; the walk starts one with a throwaway map.")
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    report = Report()
    chrome = os.environ.get("CHROME") or (MAC_CHROME if Path(MAC_CHROME).exists() else "/usr/bin/google-chrome")
    ext = str(ROOT / "extension")
    flags = [f"--disable-extensions-except={ext}", f"--load-extension={ext}", "--disable-features=DisableLoadExtensionCommandLineSwitch", "--no-sandbox"]
    if not args.show:
        flags.insert(0, "--headless=new")

    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(tempfile.mkdtemp(), executable_path=chrome, headless=False, args=flags)
        if args.har and replay.mode() in ("record", "replay"):  # only outside pages; the local server stays live
            ctx.route_from_har(args.har, url="https://**", update=replay.mode() == "record", not_found="abort" if replay.mode() == "replay" else "fallback")
        worker = ctx.service_workers[0] if ctx.service_workers else ctx.wait_for_event("serviceworker", timeout=15000)
        ext_id = worker.url.split("/")[2]

        def tab_of(page):
            return worker.evaluate("async url => (await chrome.tabs.query({})).find(t => t.url === url)?.id", page.url)

        def panel_for(page):
            panel = ctx.new_page()
            panel.goto(f"chrome-extension://{ext_id}/sidepanel.html?tab={tab_of(page)}")
            return panel

        page = ctx.new_page()
        page.goto(args.start, wait_until="domcontentloaded", timeout=60000)
        phrase, question, visited = args.phrase, args.question, []

        for hop in range(1, args.hops + 1):
            until(page, "document.readyState === 'complete' || document.body?.dataset.ready === 'yes'", 30)
            visited.append(page.url)
            panel = panel_for(page)
            report.add(hop, "page", None, squash(page.title())[:70] + " · " + page.url[:90])

            # Select the phrase the way a reader would: find it on the page, select it, let go of the mouse.
            page.bring_to_front()
            page.evaluate("getSelection().removeAllRanges()")
            selected = page.evaluate(
                SELECT,
                phrase,
            )
            shown = selected and until(
                page, "(() => { const c = document.querySelector('aha-pop')?.shadowRoot.querySelector('.chips'); return c && !c.hidden; })()", 6
            )
            report.add(hop, "the phrase is on the page and shows the in and out chips", bool(shown), phrase[:60])
            if not shown:
                break

            def press(direction):
                """Press a chip, wait for the answer, and return (status, cards the server sent)."""
                nonlocal question
                spent_since = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
                page.locator(f".chip.{direction}").click()
                if question:  # the guess or question goes with the same chip, through Ask
                    until(page, "document.querySelector('aha-pop').shadowRoot.querySelector('.pop')?.dataset.status !== 'loading'", args.wait)
                    page.locator(".pop .ask-open").click()
                    page.locator(".pop .ask input").fill(question)
                    page.locator(".pop .ask input").press("Enter")
                    question = ""
                status = until(
                    page,
                    "(() => { const s = document.querySelector('aha-pop').shadowRoot.querySelector('.pop')?.dataset.status; return ['done', 'none', 'error'].includes(s) && s; })()",
                    args.wait,
                )
                cards = list(seen["cards"])
                first = seen["first"]
                if replay.mode() == "replay" or args.fake:
                    report.add(hop, "the first answer arrives within 2.5 s", None, f"{direction}: not timed, answers are replayed or stand-ins")
                else:
                    report.add(
                        hop,
                        "the first answer arrives within 2.5 s",
                        first is not None and first <= args.first_card,
                        f"{direction}: {first or 0:.1f}s (limit {args.first_card}s)",
                    )
                calls = usage.read(spent_since)
                report.add(hop, f"cost of {direction}", None, f"${sum(c['usd'] for c in calls):.4f} over {len(calls)} Claude calls")
                report.cards.append(
                    {
                        "hop": hop,
                        "direction": direction,
                        "page": seen["page"].url if seen["page"] else "",
                        "highlight": phrase,
                        "question": question,
                        "cards": [
                            {
                                "group": c.group,
                                "quote": c.quote,
                                "pointer": c.pointer,
                                "source": c.source_title,
                                "url": c.url,
                                "kind": c.source_kind,
                                "fit": c.fit,
                            }
                            for c in cards
                        ],
                    }
                )
                for c in cards:
                    if c.group in ("own", "answer", "google"):
                        report.add(hop, f"unchecked card: {c.group}", None, squash(c.pointer)[:90])
                return status, cards

            def bring(cards, card):
                """Page the answer under the line to `card`."""
                want = cards.index(card)
                for _ in range(len(cards) + 1):
                    count = page.locator(".pop .count")
                    at = int(count.inner_text().split()[0]) - 1 if count.count() else 0
                    if at == want:
                        return True
                    page.locator(".pop .pager button").nth(1 if at < want else 0).click()
                return False

            status, inside = press("in")
            report.add(hop, "push in finished", status in ("done", "none"), f"{status or 'timed out'}; {len(inside)} quotes in this text")
            here = next((c for c in inside if c.group == "page"), None)
            if here and bring(inside, here):
                page.locator(".pop button:text('Go there')").click()
                landed = until(page, f"({FLASH}).replace(/\\s+/g, ' ').trim()", 6)
                report.add(
                    hop, "Go there lands on the quote in the page", bool(landed) and words_only(here.quote)[:40] in squash(landed), squash(landed or "")[:60]
                )

            # Out from the same selection: select it again (Go there may have moved the page) and press out.
            page.evaluate("getSelection().removeAllRanges()")
            page.evaluate(
                SELECT,
                phrase,
            )
            until(page, "(() => { const c = document.querySelector('aha-pop')?.shadowRoot.querySelector('.chips'); return c && !c.hidden; })()", 6)
            status, outside_cards = press("out")
            quotes = [c for c in inside + outside_cards if c.group in ("page", "elsewhere")]
            report.add(
                hop,
                "pop out finished with at least one checked quote",
                status == "done" and any(c.group == "elsewhere" for c in outside_cards),
                f"{status or 'timed out'}; {len(outside_cards)} answers",
            )
            for i, c in enumerate(quotes, 1):
                ok, where = quote_is_on_its_page(c, seen["page"])
                report.add(
                    hop,
                    f"quote {i} is word for word on its page",
                    ok,
                    f"{c.group}, {c.source_kind or 'page'}{', cited' if c.cited else ''}{', partial' if c.fit == 'partial' else ''}: “{squash(c.quote)[:60]}” · {where[:80]}",
                )

            outside = sorted((c for c in outside_cards if c.group == "elsewhere" and c.url), key=lambda c: (c.fit == "partial", not c.cited))
            target = outside[0] if outside else None
            if target and hop < args.hops:
                bring(outside_cards, target)
                page.locator(".pop button:text('Follow')").click()
                at_quote = until(panel, "CSS.highlights.has('aha-here') && [...CSS.highlights.get('aha-here')][0].toString()", 45)
                report.add(
                    hop,
                    "Follow opens the source in the side panel at the quote",
                    bool(at_quote) and squash(target.quote)[:40] in squash(at_quote),
                    (squash(at_quote or "") or until(panel, "document.querySelector('#reader-status')?.textContent", 2) or "")[:90],
                )

            page.reload(wait_until="domcontentloaded")
            painted = until(page, "CSS.highlights.has('aha-saved') && CSS.highlights.get('aha-saved').size", 20)
            report.add(hop, "the highlight is painted again after a reload", bool(painted), f"{painted or 0} passages")

            if not target:
                report.add(hop, "there is somewhere to follow", hop == args.hops, "no quote from another page")
                break
            if hop == args.hops:
                break
            with ctx.expect_page(timeout=30000) as arriving:
                panel.locator("#original").click()
            new_page = arriving.value
            landed = until(new_page, f"({FLASH}).replace(/\\s+/g, ' ').trim()", 45)
            report.add(
                hop, "Open original lands on the quote in the real page", bool(landed) and squash(target.quote)[:40] in squash(landed), new_page.url[:90]
            )
            new_panel = panel_for(new_page)
            # The panel keeps the trail (breadcrumb) while the source is open; the saved link arrives on the new page.
            crumbs = until(new_panel, "[...document.querySelectorAll('#steps button')].map(b => b.textContent).join(' › ')", 8)
            arrives = worker.evaluate(
                "url => fetch('http://127.0.0.1:8765/api/graph?url=' + encodeURIComponent(url)).then(r => r.json()).then(g => g.backlinks.length)", new_page.url
            )
            report.add(
                hop,
                "the trail names the page the reader came from, and the link arrives on the new page",
                bool(crumbs) and arrives > 0,
                f"{crumbs or 'no breadcrumb'} · {arrives} links arrive",
            )
            new_panel.close()
            panel.close()
            page = new_page
            words = squash(landed or target.quote).split()
            phrase = " ".join(words[:8])  # go on from the words just landed on

        map_page = ctx.new_page()
        map_page.goto(f"chrome-extension://{ext_id}/map.html")
        pages_in_map = until(map_page, "document.querySelectorAll('.page').length", 8) or 0
        followed = sum(1 for r in report.rows if r[1].startswith("Open original lands") and r[2] == "PASS")
        report.add(
            "end",
            "the map holds every page on the way",
            pages_in_map >= followed + (1 if followed else 0),
            f"{pages_in_map} pages in the map, {followed} links followed",
        )
        ctx.close()

    print(f"\n{report.failed} failed")
    if args.out:
        Path(args.out).write_text(report.markdown(f"AHA walk from {args.start}"))
        Path(args.out).with_suffix(".json").write_text(
            json.dumps({"start": args.start, "fake": args.fake, "replay": replay.mode(), "rows": report.rows, "finds": report.cards}, indent=1)
        )
        print("report:", args.out)
    sys.exit(1 if report.failed else 0)


if __name__ == "__main__":
    main()
