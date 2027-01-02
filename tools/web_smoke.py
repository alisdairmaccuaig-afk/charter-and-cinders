"""Headless browser smoke test for the pygbag build.

Serve web-dist, reach the title, then reload with a blocked runtime
download and require the loading screen to show an error.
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
ERROR_TIMEOUT_S = 10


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
            context = browser.new_context(service_workers="block")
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

            blocked = {"done": False}

            def abort_once(route):
                url = route.request.url
                critical = any(
                    token in url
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
