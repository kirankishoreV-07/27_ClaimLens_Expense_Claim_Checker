"""Record the ClaimLens demo: real UI on a running server (default http://127.0.0.1:8000), one clip per
narration segment, each as long as its voiceover + a short pause. Run: python demo/record.py [base_url]"""

import json
import pathlib
import subprocess
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent
BUILD = ROOT / "build"
CLIPS = BUILD / "clips"
CLIPS.mkdir(parents=True, exist_ok=True)
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
DUR = json.loads((BUILD / "durations.json").read_text())
PAD = 0.9  # seconds of picture after each line of narration
W, H, DSF = 1600, 900, 1.2  # -> 1920x1080 device pixels

CURSOR = """
window.addEventListener('DOMContentLoaded', () => {
  const c = document.createElement('div');
  c.style.cssText = 'position:fixed;z-index:99999;left:0;top:0;width:22px;height:22px;margin:-11px 0 0 -11px;border-radius:50%;' +
    'background:rgba(254,96,47,.28);border:2.5px solid #FE602F;pointer-events:none;transition:transform .12s';
  document.body.appendChild(c);
  addEventListener('mousemove', e => { c.style.left = e.clientX + 'px'; c.style.top = e.clientY + 'px'; }, true);
  addEventListener('mousedown', () => c.style.transform = 'scale(.7)', true);
  addEventListener('mouseup', () => c.style.transform = 'none', true);
});
"""


def api(path, body=None):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"}, method="POST" if body is not None else "GET")
    return json.loads(urllib.request.urlopen(req, timeout=120).read())


class Rec:
    """One browser context = one continuous .webm; scenes are [start, start+len] cuts of it."""

    def __init__(self, browser, name):
        self.name = name
        self.ctx = browser.new_context(viewport={"width": W, "height": H}, device_scale_factor=DSF,
                                       record_video_dir=str(BUILD / "raw" / name), record_video_size={"width": W, "height": H})
        self.ctx.add_init_script(CURSOR)
        self.page = self.ctx.new_page()
        self.page.on("dialog", lambda d: d.accept())
        self.t0 = time.monotonic()
        self.cuts = []
        self.mx, self.my = W / 2, H / 2

    def now(self):
        return time.monotonic() - self.t0

    def scene(self, sid, action):
        start = self.now()
        action(self)
        target = DUR[sid] + PAD
        left = target - (self.now() - start)
        if left > 0:
            self.page.wait_for_timeout(left * 1000)
        self.cuts.append((sid, start, self.now() - start))

    def move(self, x, y, steps=28):
        self.page.mouse.move(x, y, steps=steps)
        self.mx, self.my = x, y

    def click(self, selector, pause=250):
        el = self.page.locator(selector).first
        el.scroll_into_view_if_needed()
        b = el.bounding_box()
        self.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
        self.page.wait_for_timeout(pause)
        self.page.mouse.down()
        self.page.mouse.up()

    def scroll(self, dy, steps=30, ms=900):
        for _ in range(steps):
            self.page.mouse.wheel(0, dy / steps)
            self.page.wait_for_timeout(ms / steps)

    def close(self):
        video = self.page.video
        self.ctx.close()
        src = video.path()
        for sid, start, length in self.cuts:
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{start:.3f}", "-i", str(src), "-t", f"{length:.3f}",
                            "-vf", f"fps=30,crop={W}:{H}:0:0,scale=1920:1080:flags=lanczos,format=yuv420p", "-c:v", "libx264", "-crf", "16",
                            "-preset", "medium", "-an", str(CLIPS / f"{sid}.mp4")], check=True)
            print("clip", sid, round(length, 2))


def card(browser, sid, s, demo_url=""):
    r = Rec(browser, sid)
    url = (ROOT / "cards.html").as_uri() + f"?s={s}" + (f"&demo={demo_url}" if demo_url else "")
    r.page.goto(url)
    r.page.wait_for_load_state("networkidle")
    r.page.evaluate("document.fonts.ready")
    r.page.wait_for_timeout(300)
    r.page.evaluate("document.querySelectorAll('.s').forEach(e => { e.style.animation = 'none'; e.offsetHeight; e.style.animation = ''; });")
    r.scene(sid, lambda r: None)
    r.close()


def main():
    demo_url = sys.argv[2] if len(sys.argv) > 2 else ""
    api("/demo/reset", {})
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")
        card(browser, "01_title", "title")
        card(browser, "02_problem", "problem")

        r = Rec(browser, "ui")
        r.page.goto(BASE + "/")
        r.page.wait_for_load_state("networkidle")
        r.page.evaluate("document.fonts.ready")
        r.page.wait_for_timeout(600)

        def overview(r):
            r.move(560, 400, 40)
            r.page.wait_for_timeout(3200)
            r.scroll(520, ms=1600)
            r.page.wait_for_timeout(1500)
            r.move(380, 300, 30)

        def business(r):
            r.page.evaluate("window.scrollTo({top: document.querySelector('.card.roi').getBoundingClientRect().top + scrollY - 84, behavior: 'smooth'})")
            r.page.wait_for_timeout(1300)
            r.page.evaluate("document.querySelector('#r-n').value = 600; document.querySelector('#r-n').dispatchEvent(new Event('input'))")
            b = r.page.locator("#r-n").bounding_box()
            x0 = b["x"] + b["width"] * (600 - 200) / (20000 - 200)
            x1 = b["x"] + b["width"] * (3000 - 200) / (20000 - 200)
            r.move(x0, b["y"] + b["height"] / 2)
            r.page.mouse.down()
            r.move(x1, b["y"] + b["height"] / 2, steps=45)
            r.page.mouse.up()
            r.page.evaluate("document.querySelector('#r-n').value = 3000; document.querySelector('#r-n').dispatchEvent(new Event('input'))")
            r.page.wait_for_timeout(400)
            o = r.page.locator("#o-h").bounding_box()
            r.move(o["x"] + 40, o["y"] + 16, 30)

        def scenarios(r):
            r.click("nav button[data-go=scenarios]")
            r.page.wait_for_timeout(1200)
            r.click("#runall")
            r.page.wait_for_function("document.querySelector('#scen-sum').textContent.includes('match')", timeout=120000)
            r.page.wait_for_timeout(800)
            r.move(700, 520, 30)
            r.scroll(260, ms=1200)

        def decide(r):
            api("/demo/reset", {})  # "Run all" already submitted this bill; show the policy decision, not R1.4
            r.page.evaluate("window.scrollTo({top: 0})")
            r.page.wait_for_timeout(300)
            r.click("[data-open='1']")
            r.page.wait_for_timeout(1600)
            r.click("#go")
            r.page.wait_for_selector("#result .verdict", timeout=120000)
            r.page.wait_for_timeout(1200)
            r.move(1150, 330, 30)
            r.page.wait_for_timeout(1800)
            r.page.evaluate("window.scrollTo({top: 360, behavior: 'smooth'})")
            r.page.wait_for_timeout(1400)
            r.move(1150, 560, 30)

        def duplicate(r):
            r.page.evaluate("window.scrollTo({top: 0, behavior: 'smooth'})")
            r.page.wait_for_timeout(700)
            r.click("#f_claim_id")
            r.page.locator("#f_claim_id").fill("CLM-26-0053-RESUBMIT")
            r.page.wait_for_timeout(500)
            r.click("#go")
            r.page.wait_for_function("document.querySelector('#result .rule') && document.querySelector('#result .rule').textContent.includes('R1.4')", timeout=120000)
            r.page.wait_for_timeout(500)
            r.move(1150, 300, 30)

        def queue(r):
            for cid in ("CLM-26-0029", "CLM-26-0007"):  # dev claims the verifier routes to review
                s = next(x for x in api("/samples") if x["form"]["claim_id"] == cid)
                api("/claims", {**{k: v for k, v in s["form"].items() if k != "bill_file"}, "bill_text": s["bill_text"]})
            r.click("nav button[data-go=queue]")
            r.page.wait_for_timeout(2600)
            r.move(1000, 330, 30)
            r.page.wait_for_timeout(1600)
            r.click("[data-ok]")
            r.page.wait_for_timeout(1200)

        def results(r):
            r.click("nav button[data-go=results]")
            r.page.wait_for_timeout(5200)
            r.move(700, 420, 30)
            r.page.wait_for_timeout(1500)
            r.move(1300, 420, 30)

        r.scene("03_overview", overview)
        r.scene("04_business", business)
        r.scene("05_scenarios", scenarios)
        r.scene("06_decide", decide)
        r.scene("07_duplicate", duplicate)
        r.scene("08_queue", queue)
        r.scene("10_results", results)
        r.close()

        card(browser, "09_arch", "arch")
        card(browser, "11_close", "close", demo_url)
        browser.close()
    api("/demo/reset", {})


if __name__ == "__main__":
    main()
