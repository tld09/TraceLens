import os
import re
import socket
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from playwright.sync_api import expect, sync_playwright

from tracelens.api import create_app


def test_navigation(tmp_path):
    if not Path("frontend/dist/index.html").exists() and not os.getenv("CI"):
        pytest.skip("Build frontend first")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(
            create_app(Path("examples"), tmp_path / "browser.sqlite"),
            host="127.0.0.1",
            port=port,
            log_level="error",
        )
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.05)
        with sync_playwright() as pw:
            chrome = os.getenv("TRACELENS_CHROME")
            if not chrome and not Path(pw.chromium.executable_path).exists():
                if os.getenv("CI"):
                    pytest.fail("Release checks require Chromium")
                pytest.skip("Install Playwright chromium or set TRACELENS_CHROME")
            browser = pw.chromium.launch(executable_path=chrome)
            page = browser.new_page(viewport={"width": 1520, "height": 920})
            page.set_default_timeout(10000)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(f"http://127.0.0.1:{port}")
            launch = page.get_by_role("button", name="Run comparison", exact=True)
            launch.click()
            expect(page.get_by_role("dialog")).to_contain_text("Run only code you trust")
            page.keyboard.press("Escape")
            expect(launch).to_be_focused()
            launch.click()
            page.get_by_text("Trust and run", exact=True).click()
            expect(page.locator(".diagnosis")).to_contain_text("mutable aliasing", timeout=20000)
            expect(page.locator(".monaco-diff-editor")).to_be_visible()
            divider = page.get_by_role("separator", name="Explorer")
            divider.press("ArrowRight")
            expect(divider).to_have_attribute("aria-valuenow", "222")
            divider.press("ArrowLeft")
            inspector = page.get_by_role("separator", name="Inspector")
            inspector.press("ArrowRight")
            expect(inspector).to_have_attribute("aria-valuenow", "328")
            inspector.press("ArrowLeft")
            page.set_viewport_size({"width": 1000, "height": 700})
            divider.press("Home")
            expect(divider).to_have_attribute("aria-valuenow", "145")
            expect(page.locator(".work > aside").first).to_have_css("width", "145px")
            timeline = page.get_by_role("separator", name="Timeline")
            timeline.press("ArrowUp")
            expect(timeline).to_have_attribute("aria-valuenow", "234")
            timeline.press("ArrowDown")
            expect(
                page.locator(".lane").first.locator('[aria-current="step"]')
            ).to_have_accessible_name(re.compile("Baseline, position .*divergence"))
            page.set_viewport_size({"width": 1520, "height": 920})
            page.wait_for_timeout(500)
            if os.getenv("TRACELENS_SCREEN"):
                page.screenshot(path=".tools/ui.png")
            page.get_by_title("Previous event", exact=True).click()
            page.get_by_text("First divergence", exact=True).click()
            page.get_by_text("References", exact=True).click()
            expect(page.locator(".react-flow__node").first).to_be_visible()
            page.get_by_text("Calls", exact=True).click()
            page.get_by_text("Call tree", exact=True).click()
            expect(page.locator(".graph summary").first).to_be_visible()
            page.get_by_text("Source", exact=True).click()
            page.get_by_text("Earlier evidence", exact=False).first.click()
            expect(page.locator(".focusLine").first).to_be_visible()
            page.get_by_text("Export JSON").click()
            expect(page.get_by_role("dialog")).to_contain_text("may contain secrets")
            with page.expect_download() as downloaded:
                page.get_by_role("link", name="Download JSON").click()
            assert downloaded.value.path().stat().st_size > 1000
            page.get_by_label("Candidate", exact=True).select_option("")
            page.get_by_role("button", name="Record", exact=True).click()
            page.get_by_text("Trust and run", exact=True).click()
            expect(page.locator(".outcome")).to_contain_text("Recording complete")
            expect(page.locator(".filename")).to_have_count(1)
            page.get_by_label("Seek event").press("End")
            expect(page.locator(".activeLine").first).to_be_visible()
            expect(page.locator(".lane")).to_have_count(1)
            expect(page.locator(".var.changed")).to_have_count(0)
            remote = []
            page.on(
                "request",
                lambda r: (
                    remote.append(r.url)
                    if r.url.startswith(("http:", "https:"))
                    and not r.url.startswith(f"http://127.0.0.1:{port}/")
                    else None
                ),
            )
            page.goto(f"http://127.0.0.1:{port}/docs")
            page.locator(".opblock-summary").first.click()
            expect(page.get_by_text("Try it out", exact=True).first).to_be_visible()
            assert not remote
            assert not errors, errors
            browser.close()
    finally:
        server.should_exit = True
        thread.join(3)
