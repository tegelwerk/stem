"""End-to-end check of the viewer contract with the spectral-cube toy, in a headless browser.

Needs a running stem with the mock transcriber:

    stem serve --mock --transcriber mock --port 8443

The toy declares a spectral cube layer and logs a view state for every zoom
and pan. This script zooms and pans the map, then holds space for three mock
remarks, each with a pointer action at "this": a click on a map pixel, a band
dragged on the spectrum, a region shift-dragged on the map. It checks that each
"this" is linked to the pixel, the band and the region (items of the declared
layer, with the pixel's locus), and that the session's conformance report
reaches level 2 with no fault.

Headless Chrome only: its MediaRecorder fires onstart with the first audio
data, about when the key is released, which would place every word seconds
late. The script swaps in a recorder that reports its start at once. Real
browsers do not need this.
"""

from __future__ import annotations

import argparse
import json
import sys

from playwright.sync_api import Page, sync_playwright

SHIM = """() => { window.toy.ptt.MR = class extends MediaRecorder {
  set onstart(f) { this._f = f; } get onstart() { return this._f; }
  start(...a) { super.start(...a); const f = this._f; this._f = null; if (f) f(); } }; }"""


def remark(page: Page, line: str, act, hold_ms: int = 2600) -> None:
    page.fill("#mockLine", line)
    page.click("h1")  # out of the input, or space types into it
    page.keyboard.down(" ")
    page.wait_for_function("window.toy.ptt.current && window.toy.ptt.current.audioStart != null")
    page.wait_for_timeout(330)  # the first word starts 300 ms into the clip
    act()
    page.wait_for_timeout(hold_ms)
    page.keyboard.up(" ")
    page.wait_for_timeout(1500)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("base", nargs="?", default="http://127.0.0.1:8443")
    ap.add_argument("--chrome", default=None, help="Chrome or Chromium executable")
    ap.add_argument("--shot", default=None, help="save a screenshot here")
    a = ap.parse_args()

    with sync_playwright() as p:
        launch: dict = {"args": ["--autoplay-policy=no-user-gesture-required"]}
        if a.chrome:
            launch["executable_path"] = a.chrome
        browser = p.chromium.launch(**launch)
        page = browser.new_page(viewport={"width": 1100, "height": 1300})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(f"{a.base}/toys/spectral-cube/?base={a.base}")
        page.check("input[name=src][value=mock]")
        page.click("#open")
        page.wait_for_function("window.toy.session && window.toy.logger")
        page.evaluate(SHIM)
        box = page.locator("#stage").bounding_box()
        assert box
        x0, y0 = box["x"], box["y"]

        # Zoom and pan first: loci must still agree with the logged view states.
        page.mouse.move(x0 + 200, y0 + 120)
        for _ in range(2):
            page.mouse.wheel(0, -100)
            page.wait_for_timeout(100)
        page.mouse.move(x0 + 300, y0 + 200)
        page.mouse.down()
        page.mouse.move(x0 + 270, y0 + 180, steps=5)
        page.mouse.up()

        def click_pixel() -> None:
            page.mouse.click(x0 + 180, y0 + 100)

        def drag_band() -> None:
            page.mouse.move(x0 + 318, y0 + 330)
            page.mouse.down()
            page.mouse.move(x0 + 332, y0 + 330, steps=4)
            page.mouse.up()

        def draw_region() -> None:
            page.keyboard.down("Shift")
            page.mouse.move(x0 + 120, y0 + 60)
            page.mouse.down()
            page.mouse.move(x0 + 220, y0 + 140, steps=4)
            page.mouse.up()
            page.keyboard.up("Shift")

        remark(page, "this pixel is rich in iron", click_pixel)
        remark(page, "this band is iron K alpha", drag_band)
        remark(page, "this region has zinc", draw_region)
        page.wait_for_function("[...window.toy.rows.values()].filter(r => r.links).length >= 3")
        rows = page.evaluate(
            "[...window.toy.rows.values()].map(r => ({text: r.transcript?.text,"
            " links: r.links.links.map(l => ({word: l.word, item: l.item, type: l.event_type,"
            " locus: !!l.locus}))}))"
        )
        sid = page.evaluate("window.toy.session.session_id")
        report = page.evaluate(
            "async ([b, s]) => (await fetch(`${b}/sessions/${s}/conformance`,"
            " {headers: {Authorization: 'Bearer dev'}})).json()",
            [a.base, sid],
        )
        if a.shot:
            page.click("#checkBtn")
            page.wait_for_timeout(500)
            page.screenshot(path=a.shot, full_page=True)
        browser.close()

    got = {r["text"]: r["links"][0] for r in rows}
    print(
        json.dumps(
            {"links": got, "conformance": {k: report[k] for k in ("level", "worst_px", "counts")}},
            indent=1,
        )
    )
    checks = [
        ("pixel", got.get("this pixel is rich in iron", {}).get("item", "") or "", "cube/px:"),
        ("band", got.get("this band is iron K alpha", {}).get("item", "") or "", "cube/range:"),
        ("region", got.get("this region has zinc", {}).get("item", "") or "", "cube/roi:r1"),
    ]
    ok = True
    for name, item, want in checks:
        good = item.startswith(want)
        ok &= good
        print(f"{'ok  ' if good else 'FAIL'} {name}: {item or 'nothing'}")
    pixel_locus = got.get("this pixel is rich in iron", {}).get("locus")
    print(f"{'ok  ' if pixel_locus else 'FAIL'} pixel link carries its locus")
    print(
        f"{'ok  ' if report['level'] == 2 and report['ok'] else 'FAIL'} conformance level {report['level']}, worst {report['worst_px']} px"
    )
    for f in report["findings"][:10]:
        print("     ", f)
    if errors:
        print("page errors:", errors)
    return 0 if ok and pixel_locus and report["level"] == 2 and report["ok"] and not errors else 1


if __name__ == "__main__":
    sys.exit(main())
