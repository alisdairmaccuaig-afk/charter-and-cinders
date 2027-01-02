"""Headless browser smoke test for the pygbag build.

Serve web-dist, reach the title, tap to start, and require a playable map.
Then reload with a blocked runtime download and require an error.
"""

from __future__ import annotations

import argparse
import http.server
import socketserver
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "web-dist"
TITLE_TIMEOUT_S = 120
PLAY_TIMEOUT_S = 40
GREY_LIMIT_S = 5
ERROR_TIMEOUT_S = 10
# The pygbag page paints this grey until the game presents a frame.
GREY = (127, 127, 127)


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {
        **getattr(http.server.SimpleHTTPRequestHandler, "extensions_map", {}),
        ".wasm": "application/wasm",
        ".js": "text/javascript",
        ".data": "application/octet-stream",
        ".apk": "application/octet-stream",
    }

    def log_message(self, format, *args):  # noqa: A003
        return


def serve(directory, port):
    def handler(*args, **kwargs):
        return QuietHandler(*args, directory=str(directory), **kwargs)

    httpd = socketserver.TCPServer(("127.0.0.1", port), handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return httpd


def wait_for_title(page, timeout_s):
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        ready = page.evaluate("() => Boolean(window.ccReady)")
        if ready:
            return True
        time.sleep(0.25)
    return False


def boot_text(page):
    return page.evaluate(
        """() => {
            const stage = document.getElementById('cc-stage');
            const detail = document.getElementById('cc-detail');
            const status = document.getElementById('status');
            return [stage && stage.textContent, detail && detail.textContent,
                    status && status.textContent].filter(Boolean).join(' | ');
        }"""
    )


def looks_like_error(text):
    lowered = (text or "").lower()
    needles = (
        "could not",
        "couldn't",
        "failed",
        "error",
        "timed out",
        "stopped",
    )
    return any(needle in lowered for needle in needles)


def canvas_state(page):
    """Return canvas size, a centre pixel, and recent Python terminal lines."""
    return page.evaluate(
        """() => {
            const canvas = document.getElementById('canvas');
            const rows = [...document.querySelectorAll('.xterm-rows div')]
                .map((node) => node.textContent)
                .filter(Boolean);
            let pixel = null;
            if (canvas && canvas.width > 2 && canvas.height > 2) {
                const copy = document.createElement('canvas');
                copy.width = canvas.width;
                copy.height = canvas.height;
                const ctx = copy.getContext('2d');
                ctx.drawImage(canvas, 0, 0);
                const data = ctx.getImageData(
                    Math.floor(canvas.width / 2),
                    Math.floor(canvas.height / 2),
                    1,
                    1,
                ).data;
                pixel = [data[0], data[1], data[2]];
            }
            return {
                width: canvas ? canvas.width : 0,
                height: canvas ? canvas.height : 0,
                pixel: pixel,
                frames: window.ccFrames || 0,
                starting: Boolean(window.ccWorldStarting),
                last: rows.slice(-8),
            };
        }"""
    )


def is_grey(pixel):
    if not pixel:
        return True
    return all(abs(pixel[i] - GREY[i]) <= 8 for i in range(3))


def looks_like_progress(state):
    text = " ".join(state.get("last") or []).lower()
    needles = (
        "loading world",
        "generating world",
        "numpy",
        "compiling",
    )
    if any(needle in text for needle in needles):
        return True
    pixel = state.get("pixel")
    # The loading overlay darkens the title art, so it is not the boot grey.
    return bool(pixel) and not is_grey(pixel)


def looks_playable(state, frames_before):
    if state.get("starting"):
        return False
    if (state.get("frames") or 0) < frames_before + 5:
        return False
    pixel = state.get("pixel")
    if not pixel or is_grey(pixel):
        return False
    text = " ".join(state.get("last") or []).lower()
    if "frame: no module named" in text:
        return False
    return True


def tap_to_start(page):
    box = page.locator("#canvas").bounding_box()
    if not box:
        raise RuntimeError("game canvas is missing")
    page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)


def wait_for_play(page, timeout_s):
    """Tap to start, then wait for a map. Grey may last only a few seconds."""
    started = time.time()
    frames_before = canvas_state(page).get("frames") or 0
    tap_to_start(page)
    grey_since = None
    saw_progress = False
    saw_start = False
    last = None
    while time.time() - started < timeout_s:
        last = canvas_state(page)
        now = time.time()
        if last.get("starting"):
            saw_start = True
        if saw_start and looks_playable(last, frames_before):
            return True, now - started, last
        if looks_like_progress(last):
            saw_progress = True
            grey_since = None
        elif is_grey(last.get("pixel")):
            if grey_since is None:
                grey_since = now
            elif now - grey_since > GREY_LIMIT_S and not saw_progress:
                return False, now - started, last
        else:
            grey_since = None
        time.sleep(0.25)
    return False, time.time() - started, last


def run(port):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("FAIL  playwright is not installed")
        return 1
    if not (DIST / "index.html").is_file():
        print("FAIL  web-dist/index.html is missing; run scripts/build_web.py")
        return 1

    httpd = serve(DIST, port)
    url = f"http://127.0.0.1:{port}/"
    page_errors = []
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            # Block the service worker so a reload actually hits the network
            # and a route abort can stop a runtime download.
            context = browser.new_context(
                service_workers="block",
                viewport={"width": 1280, "height": 720},
            )
            page = context.new_page()
            page.on("pageerror", lambda exc: page_errors.append(str(exc)))
            started = time.time()
            page.goto(url, wait_until="domcontentloaded", timeout=TITLE_TIMEOUT_S * 1000)
            reached = wait_for_title(page, TITLE_TIMEOUT_S)
            title_s = time.time() - started
            if not reached:
                print(f"FAIL  title not reached in {TITLE_TIMEOUT_S}s: {boot_text(page)}")
                browser.close()
                return 1
            if page_errors:
                print("FAIL  page errors: " + "; ".join(page_errors))
                browser.close()
                return 1
            print(f"PASS  title reached in {title_s:.1f}s with no page errors")

            played, play_s, state = wait_for_play(page, PLAY_TIMEOUT_S)
            if not played:
                print(
                    f"FAIL  playable map not reached in {PLAY_TIMEOUT_S}s "
                    f"after {play_s:.1f}s: {state}"
                )
                browser.close()
                return 1
            if page_errors:
                print("FAIL  page errors after tap: " + "; ".join(page_errors))
                browser.close()
                return 1
            print(f"PASS  playable map reached in {play_s:.1f}s")

            blocked = {"done": False}

            def abort_once(route):
                req = route.request.url
                critical = any(
                    token in req
                    for token in (".wasm", ".whl", "web.tar.gz", "main.js")
                )
                if critical and not blocked["done"]:
                    blocked["done"] = True
                    route.abort()
                    return
                route.continue_()

            context.route("**/*", abort_once)
            reload_started = time.time()
            page.reload(wait_until="domcontentloaded", timeout=30_000)
            error_text = ""
            while time.time() - reload_started < ERROR_TIMEOUT_S:
                error_text = boot_text(page)
                if looks_like_error(error_text):
                    break
                time.sleep(0.2)
            error_s = time.time() - reload_started
            context.close()
            browser.close()
            if not blocked["done"]:
                print("FAIL  blocked reload never aborted a runtime download")
                return 1
            if not looks_like_error(error_text):
                print(
                    f"FAIL  blocked reload hung or showed no error "
                    f"in {ERROR_TIMEOUT_S}s: {error_text!r}"
                )
                return 1
            print(f"PASS  blocked reload showed an error in {error_s:.1f}s: {error_text}")
            return 0
    finally:
        httpd.shutdown()
        httpd.server_close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    return run(args.port)


if __name__ == "__main__":
    sys.exit(main())
