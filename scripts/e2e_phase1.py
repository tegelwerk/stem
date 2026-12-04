"""End-to-end check of the Phase 1 Talk box in a headless browser, with mocks.

Needs a running GLOSSY with the mock transcriber, e.g.

    glossy serve --mock --transcriber mock --port 8443

and Playwright. The browser records the mock microphone (tones on a schedule),
uploads real WebM/Opus clips, and the mock transcriber returns the script sent
with each clip, so the expected transcript and word times are known exactly.

Checks:
1. three scripted utterances come back with the right words, in order
2. space-bar push-to-talk works
3. two utterances recorded offline are held, then delivered after reconnect
4. resending a clip creates no second record
5. uploads that fail for several seconds are retried and delivered
6. every utterance's audio can be fetched back from the server
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("base", nargs="?", default="http://127.0.0.1:8443")
    ap.add_argument("--chrome", default=None)
    ap.add_argument("--shot", default=None)
    ap.add_argument("--token", default="dev")
    a = ap.parse_args()

    checks: list[tuple[str, bool, str]] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        checks.append((name, ok, detail))

    with sync_playwright() as p:
        launch = {"args": ["--autoplay-policy=no-user-gesture-required"]}
        if a.chrome:
            launch["executable_path"] = a.chrome
        browser = p.chromium.launch(**launch)
        page = browser.new_page(viewport={"width": 1040, "height": 1600})
        page.goto(f"{a.base}/toys/phase1-talkbox/?storage=memory")
        page.evaluate("talkbox.openSession()")
        page.wait_for_function("talkbox.session !== null", timeout=15000)
        sid = page.evaluate("talkbox.session.session_id")
        lines = page.evaluate(
            "document.getElementById('scripts').value.split('\\n').filter(Boolean)"
        )

        def done_count() -> int:
            return int(page.evaluate("[...talkbox.rows.values()].filter(r => r.transcript).length"))

        def wait_done(n: int, timeout: float = 30) -> bool:
            try:
                page.wait_for_function(
                    f"[...talkbox.rows.values()].filter(r => r.transcript).length >= {n}",
                    timeout=timeout * 1000,
                )
                return True
            except Exception:
                return False

        # 1. scripted utterances
        for _ in range(3):
            page.evaluate("talkbox.playNext()")
            page.wait_for_timeout(200)
        page.wait_for_timeout(500)
        ok = wait_done(3)
        texts = page.evaluate(
            "[...talkbox.rows.values()].filter(r => r.transcript)"
            ".sort((a,b) => a.clip.pressStart - b.clip.pressStart).map(r => r.transcript.text)"
        )
        check("scripted transcripts match", ok and texts == lines[:3], f"{texts}")

        # 2. space bar
        page.click("body", position={"x": 5, "y": 5})
        page.keyboard.down(" ")
        page.wait_for_timeout(2500)
        page.keyboard.up(" ")
        ok = wait_done(4)
        last = page.evaluate(
            "[...talkbox.rows.values()].filter(r => r.transcript)"
            ".sort((a,b) => b.clip.pressStart - a.clip.pressStart)[0].transcript.text"
        )
        check("space-bar push-to-talk", ok and last == lines[3 % len(lines)], last)

        # 3. offline then online
        page.evaluate("talkbox.setOffline(true)")
        page.evaluate("talkbox.playNext()")
        page.wait_for_timeout(3500)
        page.evaluate("talkbox.playNext()")
        page.wait_for_timeout(3500)
        held = page.evaluate("talkbox.uploader.pending().then(x => x.length)")
        page.evaluate("talkbox.setOffline(false)")
        ok = wait_done(6)
        check("offline clips held, then delivered", held == 2 and ok, f"held {held}")

        # 4. duplicate
        page.evaluate("talkbox.resendLast()")
        page.wait_for_timeout(1500)
        dups = page.evaluate("[...talkbox.rows.values()].reduce((s,r)=>s+(r.duplicates||0),0)")
        req = urllib.request.Request(
            f"{a.base}/sessions/{sid}/utterances", headers={"Authorization": f"Bearer {a.token}"}
        )
        n_server = len(json.load(urllib.request.urlopen(req)))
        check("resend creates no second record", dups == 1 and n_server == 6, f"server {n_server}")

        # 5. failing network: every upload fails for a while, then the network recovers
        page.fill("#fail", "1")
        page.click("#applyNet")
        page.evaluate("talkbox.playNext()")
        page.wait_for_timeout(3500)
        page.evaluate("talkbox.playNext()")
        page.wait_for_timeout(4000)
        page.fill("#fail", "0")
        page.click("#applyNet")
        ok = wait_done(8, timeout=60)
        attempts = page.evaluate(
            "[...talkbox.rows.values()].sort((a,b)=>a.clip.pressStart-b.clip.pressStart)"
            ".slice(-2).map(r => r.attempts)"
        )
        # The oldest clip is retried; newer ones wait behind it so order is kept.
        check(
            "failed uploads retried, delivered in order",
            ok and attempts[0] > 1,
            f"attempts {attempts}",
        )

        # 6. audio back from the server
        utts = json.load(urllib.request.urlopen(req))
        sizes = []
        for u in utts:
            r = urllib.request.urlopen(
                f"{a.base}/sessions/{sid}/utterances/{u['utterance_id']}/audio?token={a.token}"
            )
            sizes.append((len(r.read()), r.headers["content-type"]))
        check(
            "audio retrievable for every utterance",
            all(n > 1000 for n, _ in sizes),
            f"{sizes[0][1]}, {min(n for n, _ in sizes)}-{max(n for n, _ in sizes)} bytes",
        )

        lats = page.evaluate(
            "[...talkbox.rows.values()].filter(r => r.latency != null && (r.attempts||1) == 1)"
            ".map(r => r.latency)"
        )
        if lats:
            print(
                f"release → transcript (first-try uploads): median {statistics.median(lats):.0f} ms"
            )
        if a.shot:
            time.sleep(0.5)
            page.screenshot(path=a.shot, full_page=True)
        browser.close()

    for name, ok, detail in checks:
        print(f"{'PASS' if ok else 'FAIL'}  {name:42s} {detail}")
    return 0 if all(ok for _, ok, _ in checks) else 1


if __name__ == "__main__":
    sys.exit(main())
