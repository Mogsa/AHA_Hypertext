"""Screenshot baselines and an accessibility check for the panel, the map and the PDF reader.

    cd server && uv run --with playwright --with pillow --with axe-playwright-python python ../browser_test/visual.py

The real extension runs in Chrome against a stand-in server with fixed cards, so
a difference in a screenshot is about layout and style, never about content.
Each panel state is shot at 360 and 480 px wide, light and dark; the map in
light and dark; the PDF reader once. Shots are compared with the baselines in
browser_test/baselines/<machine>/ (see KEY) with a small tolerance.

  - SAME: within tolerance.            - DIFF: changed; see --out for before, after and diff.
  - NEW:  no baseline for this machine yet; the shot is in --out (fails unless --new-ok).

The exit code is 1 on any DIFF or NEW, or on a serious or critical axe-core
finding. Only Morgan accepts baselines: --accept copies the shots from --out
into baselines and needs AHA_UNLOCK=1 in the session's environment.
"""

from __future__ import annotations

import argparse
import functools
import http.server
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run as standin  # noqa: E402  (sets AHA_DB to a throwaway map and puts server/ on the path)
from aha.find import Card  # noqa: E402
from aha.server import Handler  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

# One folder per kind of machine, because fonts render differently: "linux" for cloud agents,
# "darwin" for Morgan's Mac, and "ci" for GitHub Actions (the workflow sets AHA_BASELINE_KEY=ci).
KEY = os.environ.get("AHA_BASELINE_KEY", sys.platform)
BASELINES = HERE / "baselines" / KEY
PAGE = f"http://127.0.0.1:{standin.PAGES_PORT}/v.html"
PDF = f"http://127.0.0.1:{standin.PAGES_PORT}/paper.pdf"
QUOTE = "An isotropic Gaussian has the same variance in every direction, which is what the penalty asks of the embeddings."
OUTSIDE = "An isotropic Gaussian is a normal distribution whose covariance is a multiple of the identity matrix."
WIDTHS = (360, 480)
SCHEMES = ("light", "dark")
TOLERANCE = 24  # per channel, out of 255: absorbs anti-aliasing
MAX_CHANGED = 0.002  # share of pixels allowed past the tolerance


def find(page, highlight):
    """Fixed cards for fixed words, so every run draws the same panel."""
    words = highlight.text
    if "isotropic" in words:
        section = page.section_containing(QUOTE)
        yield Card("page", QUOTE, "where the page says what it means", page.title, section.heading, section.text, page.url)
        yield Card(
            "elsewhere",
            OUTSIDE,
            "the textbook definition",
            "example.org: Normal distribution",
            "Isotropic case",
            f"Opening words of the section. {OUTSIDE} Closing words of the section.",
            "https://example.org/normal#isotropic",
            source_kind="encyclopedia",
            cited=True,
            fit="partial",
        )
    elif "wibble" in words:
        yield Card("own", "", "No page explains this phrase; it reads as a made-up word for something odd.")
    elif "broken" in words:
        raise RuntimeError("the stand-in server failed on purpose")
    elif "slow" in words:
        time.sleep(20)


def select(page, words):
    page.bring_to_front()
    page.evaluate("getSelection().removeAllRanges()")
    return page.evaluate("w => window.find(w, false, false, true)", words)


def compare(name: str, shot: Path, out: Path) -> str:
    from PIL import Image, ImageChops

    base = BASELINES / f"{name}.png"
    if not base.exists():
        return "NEW"
    before, after = Image.open(base).convert("RGB"), Image.open(shot).convert("RGB")
    if before.size != after.size:
        verdict = f"DIFF (size {before.size} -> {after.size})"
    else:
        diff = ImageChops.difference(before, after).convert("L").point(lambda v: 255 if v > TOLERANCE else 0)
        changed = diff.histogram()[255] / (diff.width * diff.height)
        if changed <= MAX_CHANGED:
            return "SAME"
        diff.save(out / f"{name}.diff.png")
        verdict = f"DIFF ({changed:.2%} of pixels)"
    shutil.copy(base, out / f"{name}.before.png")
    return verdict


def axe_check(page, label: str) -> list[str]:
    from axe_playwright_python.sync_playwright import Axe

    results = Axe().run(page)
    bad = [v for v in results.response["violations"] if v.get("impact") in ("serious", "critical")]
    return [f"{label}: {v['id']} ({v['impact']}): {v['help']} [{len(v['nodes'])} nodes]" for v in bad]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", type=Path, default=Path(tempfile.gettempdir()) / "aha-visual")
    ap.add_argument("--accept", action="store_true", help="copy this run's shots into the baselines (Morgan only)")
    ap.add_argument("--new-ok", action="store_true", help="a shot with no baseline yet is reported but does not fail (CI before its baselines exist)")
    args = ap.parse_args()
    if args.accept and os.environ.get("AHA_UNLOCK") != "1":
        sys.exit("Only Morgan accepts baselines: run with AHA_UNLOCK=1 set in your own shell.")
    out = args.out
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)

    Handler.find = staticmethod(find)
    Handler.log_message = lambda *a: None
    standin.serve(Handler, 8765)
    quiet = type("Q", (http.server.SimpleHTTPRequestHandler,), {"log_message": lambda *a: None})
    standin.serve(functools.partial(quiet, directory=str(HERE / "pages")), standin.PAGES_PORT)
    standin.make_pdf(HERE / "pages" / "paper.pdf")

    shots: list[str] = []
    problems: list[str] = []
    ext = str(HERE.parent / "extension")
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
            device_scale_factor=1,
        )
        worker = ctx.service_workers[0] if ctx.service_workers else ctx.wait_for_event("serviceworker")
        ext_id = worker.url.split("/")[2]
        page = ctx.new_page()
        page.goto(PAGE)
        tab = worker.evaluate("async url => (await chrome.tabs.query({})).find(t => t.url === url).id", PAGE)

        def shoot(target, name):
            path = out / f"{name}.png"
            target.screenshot(path=str(path), animations="disabled", caret="hide")
            shots.append(name)

        def ask(panel, tag, words, ready):
            select(page, words)
            panel.locator("#words", has_text=words).wait_for(timeout=5000)
            panel.bring_to_front()
            panel.click("#find")
            if not standin.until(panel, ready, 10):
                problems.append(f"{tag}: the panel never reached the state for {words!r}")
            time.sleep(0.2)

        def open_map(scheme):
            view = ctx.new_page()
            view.set_viewport_size({"width": 900, "height": 520})
            view.emulate_media(color_scheme=scheme, reduced_motion="reduce")
            view.goto(f"chrome-extension://{ext_id}/map.html")
            standin.until(view, "document.querySelector('.page, .empty') !== null")
            return view

        for scheme in SCHEMES:
            view = open_map(scheme)
            shoot(view, f"map-empty-{scheme}")
            view.close()

        for width in WIDTHS:
            for scheme in SCHEMES:
                tag = f"{width}-{scheme}"
                panel = ctx.new_page()
                panel.set_viewport_size({"width": width, "height": 640})
                panel.emulate_media(color_scheme=scheme, reduced_motion="reduce")
                panel.goto(f"chrome-extension://{ext_id}/sidepanel.html?tab={tab}")
                standin.until(panel, "document.readyState === 'complete'")
                page.evaluate("getSelection().removeAllRanges()")
                panel.bring_to_front()
                time.sleep(0.3)
                shoot(panel, f"panel-empty-{tag}")

                ask(panel, tag, "isotropic Gaussian, so", "document.querySelector('#count')?.textContent === '1 of 2'")
                shoot(panel, f"panel-cards-{tag}")
                if width == 360 and scheme == "light":
                    problems += axe_check(panel, "panel with cards")
                panel.click("#next")
                panel.click(".card:not([hidden]) button:text('Stretch')")
                standin.until(panel, "document.querySelector('.card:not([hidden]) .stretch mark') !== null")
                shoot(panel, f"panel-stretched-{tag}")
                ask(panel, tag, "quixotic wibble", "document.querySelector('.card:not([hidden]) .own-label') !== null")
                shoot(panel, f"panel-unsourced-{tag}")
                ask(panel, tag, "broken record", "document.querySelector('#status.error') !== null")
                shoot(panel, f"panel-error-{tag}")
                ask(panel, tag, "slow river", "!document.querySelector('#skeleton').hidden")
                shoot(panel, f"panel-loading-{tag}")
                panel.close()

        for scheme in SCHEMES:
            view = open_map(scheme)
            shoot(view, f"map-{scheme}")
            if scheme == "light":
                problems += axe_check(view, "map")
            view.close()

        reader = ctx.new_page()
        reader.set_viewport_size({"width": 900, "height": 700})
        reader.goto(f"chrome-extension://{ext_id}/reader.html?file={PDF}")
        standin.until(reader, "document.body.dataset.ready === 'yes'", 15)
        time.sleep(0.5)
        shoot(reader, "reader")
        ctx.close()

    if args.accept:
        BASELINES.mkdir(parents=True, exist_ok=True)
        for name in shots:
            shutil.copy(out / f"{name}.png", BASELINES / f"{name}.png")
        print(f"Accepted {len(shots)} baselines into {BASELINES}")
        return

    failed = 0
    lines = [f"# Screenshot check ({KEY})", "", "| Shot | Result |", "| --- | --- |"]
    for name in shots:
        verdict = compare(name, out / f"{name}.png", out)
        failed += verdict.startswith("DIFF") or (verdict == "NEW" and not args.new_ok)
        print(f"{verdict:5} {name}")
        lines.append(f"| {name} | {verdict} |")
    for p in problems:
        print("FAIL ", p)
    lines += ["", *[f"- FAIL {p}" for p in problems]]
    (out / "report.md").write_text("\n".join(lines) + "\n")
    print(f"\n{failed} of {len(shots)} shots fail; {len(problems)} other problems. Shots and report: {out}")
    sys.exit(1 if failed or problems else 0)


if __name__ == "__main__":
    main()
