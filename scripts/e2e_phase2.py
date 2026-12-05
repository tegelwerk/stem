"""End-to-end, scored check of Phase 2 in a headless browser.

Needs a running GLOSSY with the mock transcriber:

    glossy serve --mock --transcriber mock --port 8443

The Click-and-say page plays scripted utterances through the mock microphone
while a scripted pointer, driven by real pointer events on the canvas, clicks
or rests on shapes at the deictic words. Ground truth is known, so links are
scored against it.

Runs:
  A  main scenario (default 40 utterances): clicks, dwells, one and two targets
  B  pointer on a separate device whose clock is off by 200 ms to 2 s, NOT
     synced: shows how large a clock error grounding tolerates
  C  the same device after it syncs its own clock (worst skew of B)
"""

from __future__ import annotations

import argparse
import json
import sys

from playwright.sync_api import sync_playwright

TARGETS = {"click_pct": 95.0, "dwell_pct": 80.0, "two_target_pct": 85.0}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("base", nargs="?", default="http://127.0.0.1:8443")
    ap.add_argument("--chrome", default=None)
    ap.add_argument("-n", type=int, default=40)
    ap.add_argument("--skew-n", type=int, default=8)
    ap.add_argument("--skews", default="200,500,1000,2000", help="pointer clock errors to try, ms")
    ap.add_argument("--shot", default=None)
    a = ap.parse_args()

    with sync_playwright() as p:
        launch = {"args": ["--autoplay-policy=no-user-gesture-required"]}
        if a.chrome:
            launch["executable_path"] = a.chrome
        browser = p.chromium.launch(**launch)
        page = browser.new_page(viewport={"width": 1040, "height": 1500})
        page.goto(f"{a.base}/toys/phase2-click-and-say/?storage=memory")
        page.wait_for_function("window.clickSay !== undefined")
        page.evaluate("clickSay.openSession()")
        page.wait_for_function("clickSay.session !== null", timeout=20000)

        def run(n: int, seed: int) -> dict:
            page.evaluate("clickSay.reset()")
            return page.evaluate(
                f"clickSay.runScenario({n}, {seed})",
            )

        page.set_default_timeout(600_000)
        res_a = run(a.n, 1)
        if a.shot:
            page.screenshot(path=a.shot, full_page=False)
        skews = [float(x) for x in a.skews.split(",")]
        res_b = {}
        for sk in skews:
            page.evaluate(f"clickSay.setPointerDevice({sk}, 'stale')")
            res_b[sk] = run(a.skew_n, 2)
        page.evaluate(f"clickSay.setPointerDevice({skews[-1]}, 'synced')")
        res_c = run(a.skew_n, 2)
        browser.close()

    ok = True
    print(f"A  main scenario, {res_a['utterances']} utterances")
    for k, target in TARGETS.items():
        good = res_a[k] >= target
        ok &= good
        print(
            f"   {'PASS' if good else 'FAIL'}  {k:16s} {res_a[k]:6.1f}%  target {target:.0f}%   {json.dumps(res_a['counts']) if k == 'click_pct' else ''}"
        )
    print("B  pointer device clock off, not synced")
    for sk, r in res_b.items():
        print(
            f"   {sk:6.0f} ms off: click {r['click_pct']:5.1f}%  dwell {r['dwell_pct']:5.1f}%  two-target {r['two_target_pct']:5.1f}%"
        )
    print(
        f"C  {skews[-1]:.0f} ms off, device synced:  click {res_c['click_pct']:5.1f}%  dwell {res_c['dwell_pct']:5.1f}%"
    )
    restored = (
        res_c["click_pct"] >= TARGETS["click_pct"] and res_c["dwell_pct"] >= TARGETS["dwell_pct"]
    )
    ok &= restored
    print(
        f"   {'PASS' if restored else 'FAIL'}  accuracy restored after the device syncs its clock"
    )
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
