"""Optional Playwright smoke run with temporary credentials and a synthetic PDF."""

import hashlib
import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

base = Path(__file__).resolve().parents[1]
dest = Path(sys.argv[1])
dest.mkdir(exist_ok=True, parents=True)
token = secrets.token_hex(32)
with tempfile.TemporaryDirectory() as root, sync_playwright() as p:
    users = {
        "local": {
            "role": "admin",
            "institution": "Lakeside College",
            "digest": hashlib.sha256(token.encode()).hexdigest(),
        }
    }
    env = dict(
        os.environ,
        ACC_ROOT=root,
        ACC_USERS=json.dumps(users),
        ACC_INSTITUTION="Lakeside College",
        HINDSIGHT_API_KEY="",
        GEMINI_API_KEY="",
        ACC_OFFLINE="1",
    )
    browser = p.chromium.launch(
        executable_path=os.getenv("CHROME", "/usr/bin/chromium")
    )
    for mode, port in [("private:create", 18641), ("public_demo:app", 18642)]:
        cmd = [
            sys.executable,
            "-m",
            "uvicorn",
            mode,
            "--port",
            str(port),
            "--log-level",
            "warning",
        ]
        if mode.startswith("private"):
            cmd.append("--factory")
        server = subprocess.Popen(cmd, cwd=base / "app", env=env)
        url = f"http://127.0.0.1:{port}"
        try:
            for _ in range(100):
                if server.poll() is not None:
                    raise RuntimeError("Server stopped")
                try:
                    urllib.request.urlopen(url + "/api/health", timeout=1).close()
                    break
                except OSError:
                    time.sleep(0.1)
            page = browser.new_page()
            page.set_default_timeout(15000)
            page.goto(url)
            if port == 18641:
                page.fill("#token", token)
                page.click("#login button")
                page.set_input_files(
                    "input[type=file]", next((base / "data/batch2").glob("*.pdf"))
                )
                page.click("#upload button")
                page.wait_for_selector("#queue article")
                page.select_option("select", "escalate")
                page.fill("textarea", "Please verify the original")
                page.click("#queue form button")
                page.get_by_text("Escalated · Final decision needed").wait_for()
                page.select_option("select", "reject")
                page.fill("textarea", "Original endorsement requires verification.")
                page.click("#queue form button")
                page.wait_for_selector("#history article")
                name = "desk"
            else:
                page.click("#next")
                page.click("#next")
                assert "Suggestion" in page.text_content("#status")
                name = "walkthrough"
            for w, h in [(1366, 900), (390, 844)]:
                page.set_viewport_size({"width": w, "height": h})
                assert page.evaluate(
                    "document.documentElement.scrollWidth <= innerWidth"
                )
                page.screenshot(path=dest / f"{name}-{w}.png", full_page=True)
            if port == 18641:
                page.on("dialog", lambda d: d.accept())
                page.get_by_text("Withdraw ruling").click()
                page.get_by_text("R-002 · Withdrawn").wait_for()
                page.click("#logout")
            else:
                page.click("#next")
                assert "Abstention" in page.text_content("#status")
                page.click("#next")
                assert "removed" in page.inner_text("#action")
            print(mode, "passed")
            page.close()
        finally:
            server.terminate()
            server.wait(timeout=10)
    browser.close()
