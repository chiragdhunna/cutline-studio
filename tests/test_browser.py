import os
import socket
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from playwright.sync_api import expect, sync_playwright

from cutline.api import create_app
from cutline.config import Settings


@pytest.fixture
def origin(tmp_path):
    app = create_app(Settings(data_dir=tmp_path))
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(32)
        port = listener.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, log_level="error"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.025)
            assert server.started
            yield f"http://127.0.0.1:{port}"
        finally:
            server.should_exit = True
            thread.join(timeout=5)


@pytest.mark.browser
def test_chromium_sample_workflow_and_download(origin):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 1024})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(origin)
        expect(page.get_by_role("heading", name="Video workspace")).to_be_visible()
        expect(page.get_by_label("Source audio waveform")).to_be_visible()
        page.get_by_role("button", name="Scene 3, 00:14").click()
        expect(page.locator("#current-time")).to_have_text("00:14")
        page.get_by_role("button", name="Scene 1, 00:00").click()
        screenshots = os.getenv("CUTLINE_SCREENSHOTS")
        if screenshots:
            page.screenshot(path=Path(screenshots) / "studio.png", full_page=True)
        page.get_by_role("button", name="How Cutline works").click()
        expect(page.get_by_role("dialog")).to_be_visible()
        page.keyboard.press("Escape")
        page.get_by_role("button", name="Generate edit").click()
        export = page.get_by_role("link", name="Download MP4")
        expect(export).to_be_visible(timeout=70000)
        page.get_by_role("tab", name="Transcript").click()
        expect(page.get_by_text("we left before sunrise", exact=False)).to_be_visible()
        page.keyboard.press("ArrowRight")
        expect(page.get_by_text("Sample reference transcript", exact=True)).to_be_visible()
        page.get_by_role("button", name="Preview edit").click()
        expect(page.get_by_label("Edited video preview")).to_have_js_property("videoWidth", 960)
        with page.expect_download() as download_info:
            export.click()
        download = download_info.value
        assert download.suggested_filename == "Cutline-edit.mp4"
        assert download.failure() is None
        page.get_by_role("button", name="Recent edits").click()
        page.get_by_role("button", name="Open edit").click()
        expect(export).to_be_visible()
        page.locator("#file").set_input_files(
            {"name": "invalid.txt", "mimeType": "text/plain", "buffer": b"x"}
        )
        expect(page.get_by_role("alert")).to_contain_text("Choose a supported video file")
        assert not errors
        browser.close()


@pytest.mark.browser
def test_mobile_layout_and_settings(origin):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(
            viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True
        )
        page.goto(origin, wait_until="networkidle")
        assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
        portrait = page.get_by_role("radio", name="9:16 Portrait")
        portrait.check()
        expect(portrait).to_be_checked()
        captions = page.get_by_role("switch", name="Auto captions", exact=False)
        captions.uncheck()
        expect(captions).not_to_be_checked()
        screenshots = os.getenv("CUTLINE_SCREENSHOTS")
        if screenshots:
            page.screenshot(path=Path(screenshots) / "studio-mobile.png", full_page=True)
        browser.close()
