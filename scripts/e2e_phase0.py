"""End-to-end check of the Phase 0 toy in a headless browser.

Needs a running GLOSSY in mock mode (``glossy serve --mock``) and Playwright.
Opens a session, then injects clock faults and checks the estimate follows them:

1. no faults: offset near 0
2. server clock +500 ms: offset near +500
3. browser clock -300 ms on top: offset near +800
4. 80 ms extra uplink delay: offset shifts by about +40 (half the asymmetry)
5. server jitter 5 ms and 20 % failed requests: estimate still within 10 ms

Usage: python scripts/e2e_phase0.py [base-url] [--chrome /usr/bin/google-chrome] [--shot out.png]
"""

from __future__ import annotations

import argparse
import sys

from playwright.sync_api import sync_playwright


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("base", nargs="?", default="http://127.0.0.1:8443")
    ap.add_argument("--chrome", default=None)
    ap.add_argument("--shot", default=None)
    a = ap.parse_args()

    results: list[tuple[str, float, float, bool]] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=a.chrome) if a.chrome else p.chromium.launch()
        page = browser.new_page(viewport={"width": 1000, "height": 1300})
        page.goto(f"{a.base}/toys/phase0-session/")
        page.fill("#every", "1")
        page.click("#open")
        page.wait_for_function("window.glossyToy.points.length >= 3", timeout=20000)

        def offset_after(settle_points: int = 3) -> float:
            n = page.evaluate("window.glossyToy.points.length")
            page.wait_for_function(
                f"window.glossyToy.points.length >= {n + settle_points}", timeout=30000
            )
            return float(page.evaluate("window.glossyToy.points.at(-1).offset"))

        def server(off: float = 0, jit: float = 0, dly: float = 0) -> None:
            page.fill("#s_off", str(off))
            page.fill("#s_jit", str(jit))
            page.fill("#s_del", str(dly))
            page.click("#applyServer")

        def client(off: float = 0, up: float = 0, fail: float = 0) -> None:
            page.fill("#c_off", str(off))
            page.fill("#c_up", str(up))
            page.fill("#c_fail", str(fail))
            page.click("#applyClient")

        def check(name: str, expected: float, tol: float) -> None:
            got = offset_after()
            results.append((name, expected, got, abs(got - expected) <= tol))

        check("no faults", 0, 5)
        server(off=500)
        check("server +500 ms", 500, 5)
        client(off=-300)
        check("browser -300 ms", 800, 5)
        client(off=-300, up=80)
        check("uplink +80 ms", 840, 8)
        client(off=0, up=0, fail=0.2)
        server(off=0, jit=5)
        check("jitter 5 ms, 20 % failures", 0, 10)
        server()
        client()
        if a.shot:
            offset_after()
            page.screenshot(path=a.shot, full_page=True)
        browser.close()

    ok = all(r[3] for r in results)
    for name, exp, got, good in results:
        print(f"{'PASS' if good else 'FAIL'}  {name:28s} expected {exp:7.1f}  got {got:7.1f}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
