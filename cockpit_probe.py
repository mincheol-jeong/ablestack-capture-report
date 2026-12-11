import json
from pathlib import Path
import sys


sys.path.insert(0, "/usr/share/ablestack/capture-report")
from browser import CaptureError, authenticate, capture_page, local_driver


SETTINGS = {
    "stock": (None, []),
    "shell-gl": (None, ["--enable-gpu", "--use-angle=gl"]),
    "shell-vulkan": (None, ["--enable-gpu", "--use-angle=vulkan"]),
    "full-chrome": ("/opt/chrome-linux64/chrome", []),
}
APP = "http://127.0.0.1:9090"
TARGET = {
    "kind": "cockpit", "login_url": APP + "/", "url": APP + "/system/terminal",
    "route": ("path", "/system/terminal"), "terminal": True, "ssh": None,
    "selectors": {}, "settle_seconds": 0, "timeout_seconds": 8,
}
BROWSER_ERROR_PROBE = r"""
window.cockpitTestErrors = [];
window.addEventListener('error', e => {
  const message = String(e.message || '').slice(0, 300);
  if (message && window.cockpitTestErrors.length < 8) window.cockpitTestErrors.push(message);
});
"""
FRAME_PROBE = r"""
if (!location.pathname.endsWith('/terminal.html')) return null;
return {
  xterm: document.querySelectorAll('.xterm').length,
  input: document.querySelectorAll('.xterm-helper-textarea').length,
  webgl2: !!document.createElement('canvas').getContext('webgl2'),
  errors: window.cockpitTestErrors || [],
};
"""

for selection in sys.argv[1:]:
    binary, flags = SETTINGS[selection]
    with local_driver(8) as driver:
        request = driver.request

        def configured_request(method, path, body=None):
            if method == "POST" and path == "/session":
                chrome = body["capabilities"]["alwaysMatch"]["goog:chromeOptions"]
                if binary:
                    chrome["binary"] = binary
                chrome["args"].extend(flags)
            return request(method, path, body)

        driver.request = configured_request
        try:
            with driver.page(TARGET):
                driver.command("POST", "/goog/cdp/execute", {
                    "cmd": "Page.addScriptToEvaluateOnNewDocument", "params": {"source": BROWSER_ERROR_PROBE},
                })
                authenticate(driver, TARGET, "reporttest", Path("/run/cockpit-test-pass").read_text().strip())
                print(selection, "authenticated", flush=True)
                try:
                    screenshots, _ = capture_page(driver, TARGET)
                    print(selection, "capture succeeded", len(screenshots[0]), flush=True)
                except CaptureError as error:
                    print(selection, "capture failed", str(error), flush=True)
                print(selection, "terminal frame", json.dumps(driver.frame_script("iframe", FRAME_PROBE)), flush=True)
        except CaptureError as error:
            print(selection, "browser or login failure", str(error), flush=True)
