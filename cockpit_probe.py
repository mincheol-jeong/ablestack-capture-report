import json
import os
import shutil
import socket
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import urlopen

sys.path.insert(0, "/usr/share/ablestack/capture-report")
from browser import CaptureError, capture_page, local_driver

FRAME_PROBE = r"""
return {
  path: location.pathname,
  xterm: document.querySelectorAll('.xterm').length,
  input: document.querySelectorAll('.xterm-helper-textarea').length,
  missingWebGL: document.body?.innerText.includes('WebGL2'),
};
"""

for selection in sys.argv[1:]:
    args = [] if selection == "stock" else ["--use-gl=angle", "--use-angle=swiftshader"]
    with socket.socket() as reserve:
        reserve.bind(("127.0.0.1", 0))
        port = reserve.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    path = "/cockpit/@localhost/system/terminal.html"
    target = {"kind": "cockpit", "login_url": base + "/", "url": base + path,
              "route": ("path", path), "terminal": True, "ssh": None,
              "selectors": {}, "settle_seconds": 0, "timeout_seconds": 8}
    with subprocess.Popen([
        "/usr/libexec/cockpit-ws", "--local-session", shutil.which("cockpit-bridge"),
        "--address", "127.0.0.1", "--port", str(port),
    ], cwd=os.environ["HOME"]) as service:
        try:
            for _ in range(20):
                try:
                    with urlopen(target["url"], timeout=1) as response:
                        print(selection, "terminal component HTTP", response.status, flush=True)
                    break
                except URLError:
                    time.sleep(0.25)
            else:
                raise AssertionError("Cockpit test component did not start")
            with local_driver(8) as driver:
                request = driver.request

                def configured_request(method, path, body=None):
                    if method == "POST" and path == "/session":
                        body["capabilities"]["alwaysMatch"]["goog:chromeOptions"]["args"].extend(args)
                    return request(method, path, body)

                driver.request = configured_request
                with driver.page(target):
                    driver.navigate(target["url"])
                    print(selection, "page WebGL2",
                          driver.script("return Boolean(document.createElement('canvas').getContext('webgl2'));"),
                          flush=True)
                    try:
                        screenshots, _ = capture_page(driver, target)
                        print(selection, "capture succeeded", len(screenshots[0]), flush=True)
                    except CaptureError as error:
                        print(selection, "capture failed", str(error), flush=True)
                        if selection != "stock":
                            print(selection, "terminal component after failure",
                                  json.dumps(driver.script(FRAME_PROBE)), flush=True)
                            raise
                    print(selection, "terminal component", json.dumps(driver.script(FRAME_PROBE)), flush=True)
        finally:
            service.terminate()
