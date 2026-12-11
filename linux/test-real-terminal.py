"""Run the installed capture tool against Rocky's actual local Cockpit component."""

import os
import shutil
import socket
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import urlopen

sys.path.insert(0, "/usr/share/ablestack/capture-report")
from browser import capture_page, local_driver


with socket.socket() as reserve:
    reserve.bind(("127.0.0.1", 0))
    port = reserve.getsockname()[1]
base = f"http://127.0.0.1:{port}"
path = "/cockpit/@localhost/system/terminal.html"
target = {"kind": "cockpit", "login_url": base + "/", "url": base + path,
          "route": ("path", path), "terminal": True, "ssh": None,
          "selectors": {}, "settle_seconds": 0, "timeout_seconds": 12}
with subprocess.Popen([
    "/usr/libexec/cockpit-ws", "--local-session", shutil.which("cockpit-bridge"),
    "--address", "127.0.0.1", "--port", str(port),
], cwd=os.environ["HOME"]) as service:
    try:
        for _ in range(20):
            try:
                with urlopen(target["url"], timeout=1) as response:
                    assert response.status == 200
                break
            except URLError:
                time.sleep(0.25)
        else:
            raise AssertionError("Cockpit test component did not start")
        with local_driver(12) as driver, driver.page(target):
            assert driver.cockpit_software_renderer, "Software rendering was not selected on the GPU-less runner."
            driver.navigate(target["url"])
            images, _ = capture_page(driver, target)
            assert len(images) == 1 and len(images[0]) > 20000
            assert driver.script("return !!document.querySelector('.xterm-helper-textarea');")
            assert driver.script("return document.querySelector('.xterm-accessibility-tree')"
                                 "?.textContent.includes('$ java --version');")
        print("Installed RPM captured the genuine Cockpit terminal with automatic WebGL2 recovery.", flush=True)
    finally:
        service.terminate()
