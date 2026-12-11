"""Capture with an installed Edge browser over its private DevTools pipes."""

import base64
from collections import deque
from contextlib import ExitStack, contextmanager, suppress
import json
import os
from pathlib import Path
from queue import Empty, Queue
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
import time

from browser import CONNECTION_ERRORS, FORM, FRAMES, CaptureError, DriverError, check_origin
from console_text import console_text, print_application_version


class DevToolsPipe:
    def __init__(self, reader, writer):
        self.writer = writer
        self.messages = Queue()
        self.next_id = 0
        self.loaded = deque(maxlen=64)
        self.thread = Thread(target=self.read_messages, args=(reader,), daemon=True)
        self.thread.start()

    def read_messages(self, reader):
        pending = bytearray()
        try:
            while chunk := os.read(reader, 65536):
                first, *rest = chunk.split(b"\0")
                pending.extend(first)
                if rest:
                    self.messages.put(json.loads(pending))
                    for message in rest[:-1]:
                        self.messages.put(json.loads(message))
                    pending = bytearray(rest[-1])
        except (OSError, ValueError):
            pass
        finally:
            self.messages.put(None)

    def receive(self, deadline):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise DriverError("timeout")
        try:
            message = self.messages.get(timeout=remaining)
        except Empty:
            raise DriverError("timeout") from None
        if message is None:
            raise DriverError("Edge DevTools 연결 종료")
        if message.get("method") == "Page.lifecycleEvent":
            event = message["params"]
            if event["name"] == "DOMContentLoaded":
                self.loaded.append((message.get("sessionId"), event["frameId"], event["loaderId"]))
        return message

    def request(self, method, params=None, *, session=None, timeout):
        self.next_id += 1
        command = {"id": self.next_id, "method": method, "params": params or {}}
        if session is not None:
            command["sessionId"] = session
        deadline = time.monotonic() + timeout
        payload = memoryview(json.dumps(command).encode("ascii") + b"\0")
        try:
            while payload:
                payload = payload[os.write(self.writer, payload):]
        except OSError:
            raise DriverError("Edge DevTools 연결 종료") from None
        while True:
            reply = self.receive(deadline)
            if reply.get("id") != command["id"]:
                continue
            if "error" in reply:
                message = reply["error"].get("message", "")
                if any(marker in message for marker in ("Cannot find context", "Execution context was destroyed",
                                                        "Could not find object with given id")):
                    raise DriverError("stale element reference")
                if "No frame for given id" in message:
                    raise DriverError("no such frame")
                raise DriverError(f"Edge DevTools 명령 실패 ({method})")
            return reply.get("result", {})


class EdgeDriver:
    def __init__(self, connection, timeout):
        self.connection = connection
        self.timeout = timeout
        self.session = None

    def command(self, method, params=None):
        return self.connection.request(method, params, session=self.session, timeout=self.timeout)

    @contextmanager
    def page(self, target):
        self.timeout = target["timeout_seconds"]
        context = self.command("Target.createBrowserContext")["browserContextId"]
        try:
            tab = self.command("Target.createTarget", {"url": "about:blank", "browserContextId": context})["targetId"]
            self.session = self.command("Target.attachToTarget", {"targetId": tab, "flatten": True})["sessionId"]
            self.command("Page.enable")
            self.command("Page.setLifecycleEventsEnabled", {"enabled": True})
            self.command("Emulation.setDeviceMetricsOverride", {
                "width": 1920, "height": 1080, "deviceScaleFactor": 1, "mobile": False,
            })
            self.command("Security.setIgnoreCertificateErrors", {"ignore": target.get("allow_untrusted_tls", False)})
            self.connection.request("Browser.setDownloadBehavior", {"behavior": "deny", "browserContextId": context},
                                    timeout=self.timeout)
            yield
        finally:
            self.session = None
            with suppress(DriverError):
                self.connection.request("Target.disposeBrowserContext", {"browserContextId": context}, timeout=3)

    def navigate(self, url):
        result = self.command("Page.navigate", {"url": url})
        error = result.get("errorText")
        if error:
            code = error.removeprefix("net::")
            if code.startswith("ERR_CERT_"):
                raise DriverError("insecure certificate")
            if code in CONNECTION_ERRORS:
                raise CaptureError(f"접속 오류({code}). 관리 PC에서 주소와 연결을 확인합니다.")
            raise DriverError("Edge 페이지 이동 실패")
        loader = result.get("loaderId")
        if loader:
            key = (self.session, result["frameId"], loader)
            deadline = time.monotonic() + self.timeout
            while key not in self.connection.loaded:
                self.connection.receive(deadline)

    def evaluate(self, source, *args, context=None, by_value=True):
        expression = "(function () {" + source + "\n}).apply(null, " + json.dumps(args) + ")"
        params = {"expression": expression, "returnByValue": by_value, "awaitPromise": True}
        if context is not None:
            params["contextId"] = context
        reply = self.command("Runtime.evaluate", params)
        if "exceptionDetails" in reply:
            raise DriverError("javascript error")
        return reply["result"].get("value" if by_value else "objectId")

    def script(self, source, *args):
        return self.evaluate(source, *args)

    def check_origin(self, url):
        return check_origin(self.script("return location.href;"), url)

    def field(self, selector):
        return self.evaluate(FORM, selector, by_value=False)

    def element_call(self, element, function, *values):
        reply = self.command("Runtime.callFunctionOn", {
            "objectId": element, "functionDeclaration": function, "returnByValue": True,
            "arguments": [{"value": value} for value in values],
        })
        if "exceptionDetails" in reply or not reply["result"].get("value"):
            raise DriverError("element not interactable")

    def type_into(self, element, text):
        self.element_call(element, """function(value) {
          if (!this.isConnected || !this.matches('input') || this.disabled || this.readOnly) return false;
          this.focus();
          Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(this, value);
          this.dispatchEvent(new Event('input', {bubbles: true, composed: true}));
          this.dispatchEvent(new Event('change', {bubbles: true}));
          return this.value === value;
        }""", text)

    def click(self, element):
        self.element_call(element, """function() {
          if (!this.isConnected || this.matches(':disabled,[aria-disabled="true"]')) return false;
          this.click();
          return true;
        }""")

    def frame_script(self, selector, source, *args):
        frames = self.evaluate(FRAMES, selector, by_value=False)
        entries = self.command("Runtime.getProperties", {"objectId": frames, "ownProperties": True})["result"]
        for entry in entries:
            if not entry["name"].isdigit():
                continue
            element = entry["value"]["objectId"]
            frame = self.command("DOM.describeNode", {"objectId": element})["node"].get("frameId")
            if frame is not None:
                world = self.command("Page.createIsolatedWorld", {"frameId": frame, "worldName": "CaptureReport"})
                result = self.evaluate(source, *args, context=world["executionContextId"])
                if result:
                    return result
        return None

    def screenshot(self, clip=None):
        params = {"format": "png"}
        if clip is not None:
            params.update(captureBeyondViewport=True, clip={**clip, "scale": 1})
        try:
            return base64.b64decode(self.command("Page.captureScreenshot", params)["data"], validate=True)
        except (KeyError, ValueError, TypeError):
            raise CaptureError("브라우저 PNG 응답을 읽을 수 없습니다.") from None


def installed_edge():
    for variable in ("ProgramFiles(x86)", "ProgramFiles", "LocalAppData"):
        folder = os.environ.get(variable)
        if folder:
            path = Path(folder) / "Microsoft" / "Edge" / "Application" / "msedge.exe"
            if path.is_file():
                return path
    raise CaptureError("Edge 대체 실행에 사용할 Microsoft Edge 설치 경로를 찾지 못했습니다.")


def start_with_pipes(args, read, write):
    from msvcrt import get_osfhandle

    handles = [get_osfhandle(read), get_osfhandle(write)]
    try:
        for handle in handles:
            os.set_handle_inheritable(handle, True)
        startup = subprocess.STARTUPINFO(lpAttributeList={"handle_list": handles})
        switch = f"--remote-debugging-io-pipes={handles[0]},{handles[1]}"
        return subprocess.Popen([*args, switch, "about:blank"], startupinfo=startup, close_fds=True,
                                creationflags=subprocess.CREATE_NO_WINDOW, stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    finally:
        for handle in handles:
            os.set_handle_inheritable(handle, False)


@contextmanager
def local_edge(timeout):
    binary = installed_edge()
    with TemporaryDirectory(prefix="ablestack-edge-", ignore_cleanup_errors=True) as profile, ExitStack() as stack:
        args = [str(binary), "--headless=new", "--remote-debugging-pipe", f"--user-data-dir={profile}",
                "--no-first-run", "--no-default-browser-check", "--disable-background-networking", "--lang=ko-KR"]
        with ExitStack() as inherited:
            child_read, parent_write = os.pipe()
            inherited.callback(os.close, child_read)
            stack.callback(os.close, parent_write)
            parent_read, child_write = os.pipe()
            inherited.callback(os.close, child_write)
            stack.callback(os.close, parent_read)
            try:
                process = start_with_pipes(args, child_read, child_write)
            except OSError:
                raise CaptureError("Edge 대체 실행에 실패했습니다. Edge의 실행 권한을 확인합니다.") from None
        connection = DevToolsPipe(parent_read, parent_write)
        try:
            driver = EdgeDriver(connection, timeout)
            try:
                with driver.page({"timeout_seconds": min(timeout, 15)}):
                    if driver.script("return document.readyState;") != "complete":
                        raise DriverError("Edge 테스트 탭 준비 실패")
            except DriverError:
                raise CaptureError("Edge DevTools를 시작하지 못했습니다. Edge 버전과 실행 정책을 확인합니다.") from None
            product = connection.request("Browser.getVersion", timeout=timeout).get("product", "")
            name = "Microsoft Edge " + product.partition("/")[2] if "/" in product else "Microsoft Edge"
            print(console_text(f"설치된 {name} 사용 (DevTools 대체 모드)",
                               f"Using installed {name} (DevTools fallback mode)"), flush=True)
            print_application_version()
            yield driver
        finally:
            with suppress(DriverError):
                connection.request("Browser.close", timeout=1)
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            connection.thread.join(timeout=1)
