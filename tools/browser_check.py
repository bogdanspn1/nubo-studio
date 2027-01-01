"""Exercise the packaged static demo in CI and record only the generated silent fixture."""

from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import threading
import time
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "build" / "previews"
OUT.mkdir(parents=True, exist_ok=True)
size = {"width": 1440, "height": 960}


def wait_until_playing(page, target_ms):
    seek = page.locator("#seek")
    deadline = time.monotonic() + 12
    while time.monotonic() < deadline:
        if int(seek.input_value()) >= target_ms:
            return
        time.sleep(.08)
    raise AssertionError(f"Preview did not reach {target_ms} ms")


def exercise(browser, base, locale):
    options = {"viewport": size, "locale": locale}
    if locale == "en":
        options.update(record_video_dir=str(OUT), record_video_size=size)
    ctx = browser.new_context(**options)
    errors = []
    page = ctx.new_page()
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("request", lambda req: errors.append(req.url) if "/api/" in req.url else None)
    page.set_default_timeout(12000)
    page.goto(base + "/demo/?lang=" + locale)
    page.wait_for_selector("#save:enabled")
    assert page.locator("html").get_attribute("lang") == locale
    assert page.locator("#saveKfn").count() == 0
    assert page.locator("#list input").count() == 4
    assert ".nbo" in page.locator("#save").inner_text()
    page.screenshot(path=OUT / f"editor-{locale}.png")
    page.locator("#start").click()
    page.locator("#play").click()
    wait_until_playing(page, 2000)
    page.locator("#fullscreen").click()
    page.locator("#stagePlay").wait_for(state="visible")
    page.mouse.move(0, 0)
    wait_until_playing(page, 5200)
    page.screenshot(path=OUT / f"stage-{locale}.png")
    wait_until_playing(page, 9700)
    page.keyboard.press("Space")
    page.keyboard.press("Escape")
    page.locator("#stagePlay").wait_for(state="hidden")
    assert page.locator("#list input").count() == 4
    with page.expect_download() as dl:
        page.locator("#save").click()
    assert dl.value.path().read_bytes()[:4] == b"NUBO"
    assert not errors, errors
    video = page.video
    ctx.close()
    if video:
        Path(video.path()).rename(OUT / "walkthrough.webm")


with ThreadingHTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=str(ROOT / "build"))) as httpd:
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            for lang in ("en", "ru"):
                exercise(browser, f"http://127.0.0.1:{httpd.server_port}", lang)
            browser.close()
    finally:
        httpd.shutdown()
