"""Windows 실행 파일의 브라우저 준비와 보고서 생성을 담당합니다."""

import argparse
from contextlib import ExitStack, contextmanager, suppress
from functools import partial
import os
import re
import sys

try:
    from playwright.sync_api import Error, TimeoutError, sync_playwright
except (ImportError, OSError):
    sync_playwright = None

from browser import CONNECTION_ERRORS, FORM, FRAMES, CaptureError, DriverError, check_origin
from capture_report import run_cli
from console_text import console_reason, console_text, print_application_version

BRANDED_BROWSERS = {"chrome": ("chrome", "Google Chrome"), "edge": ("msedge", "Microsoft Edge")}


def browser_error(exc):
    if isinstance(exc, TimeoutError):
        return DriverError("timeout")
    if any(message in exc.message for message in (
        "Execution context was destroyed", "Cannot find context", "Frame was detached",
    )):
        return DriverError("stale element reference")
    return DriverError("브라우저 명령 실패")


class PlaywrightDriver:
    def __init__(self, browser, timeout):
        self.browser = browser
        self.timeout = timeout
        self.tab = None

    @contextmanager
    def page(self, target):
        self.timeout = target["timeout_seconds"]
        context = None
        try:
            context = self.browser.new_context(
                viewport={"width": 1920, "height": 1080}, device_scale_factor=1,
                locale="ko-KR", accept_downloads=False,
                ignore_https_errors=target.get("allow_untrusted_tls", False),
            )
            context.set_default_timeout(self.timeout * 1000)
            self.tab = context.new_page()
            yield
        except Error as exc:
            raise browser_error(exc) from None
        finally:
            self.tab = None
            if context is not None:
                with suppress(Error):
                    context.close()

    def navigate(self, url):
        try:
            self.tab.goto(url, wait_until="domcontentloaded")
        except Error as exc:
            match = re.search(r"\bnet::(ERR_[A-Z_]+)\b", exc.message)
            if match and match[1].startswith("ERR_CERT_"):
                raise DriverError("insecure certificate") from None
            if match and match[1] in CONNECTION_ERRORS:
                raise CaptureError(f"접속 오류({match[1]}). 관리 PC에서 주소와 연결을 확인합니다.") from None
            raise browser_error(exc) from None

    def check_origin(self, url):
        return check_origin(self.tab.url, url)

    def script(self, source, *args, frame=None, handle=False):
        scope = frame if frame is not None else self.tab
        evaluate = scope.evaluate_handle if handle else scope.evaluate
        try:
            return evaluate("(args) => (function () {" + source + "}).apply(null, args)", list(args))
        except Error as exc:
            raise browser_error(exc) from None

    def field(self, selector):
        result = self.script(FORM, selector, handle=True)
        element = result.as_element()
        if element is None:
            with suppress(Error):
                result.dispose()
        return element

    def type_into(self, element, text):
        try:
            element.fill(text)
        except Error as exc:
            raise browser_error(exc) from None
        finally:
            with suppress(Error):
                element.dispose()

    def click(self, element):
        try:
            element.click()
        except Error as exc:
            raise browser_error(exc) from None
        finally:
            with suppress(Error):
                element.dispose()

    def screenshot(self, clip=None):
        try:
            return self.tab.screenshot(type="png", full_page=clip is not None, clip=clip)
        except Error as exc:
            raise browser_error(exc) from None

    def frame_script(self, selector, source, *args):
        frames = self.script(FRAMES, selector, handle=True)
        entries = {}
        try:
            entries = frames.get_properties()
            for entry in entries.values():
                element = entry.as_element()
                frame = element.content_frame() if element is not None else None
                if frame is not None:
                    result = self.script(source, *args, frame=frame)
                    if result:
                        return result
        except Error as exc:
            raise browser_error(exc) from None
        finally:
            for entry in (frames, *entries.values()):
                with suppress(Error):
                    entry.dispose()
        return None


def launch_browser(chromium, timeout, choice="auto"):
    options = {"chromium_sandbox": True, "timeout": timeout * 1000}
    if choice == "auto":
        candidates = ("edge", "chrome") if os.environ.get("ABLESTACK_PREFER_EDGE") == "true" else ("chrome", "edge")
    else:
        candidates = (choice,)
    for candidate in candidates:
        channel, name = BRANDED_BROWSERS[candidate]
        try:
            browser = chromium.launch(channel=channel, **options)
        except Error as exc:
            if f"distribution '{channel}' is not found" not in exc.message:
                raise CaptureError(f"설치된 {name}을 시작하지 못했습니다. Windows의 브라우저 실행 정책을 확인합니다.") from None
            if choice != "auto":
                raise CaptureError(f"{name} 설치 경로를 찾지 못했습니다. 브라우저를 설치하거나 --browser auto로 실행하세요.") from None
        else:
            print(console_text(f"설치된 {name} {browser.version} 사용", f"Using installed {name} {browser.version}"), flush=True)
            return browser

    executable = os.environ.get("ABLESTACK_CAPTURE_BROWSER")
    if not executable:
        raise CaptureError("검증된 캡처용 Chromium을 찾지 못했습니다. CaptureReport에서 다시 실행하세요.")
    try:
        browser = chromium.launch(executable_path=executable, **options)
    except Error:
        raise CaptureError("캡처용 Chromium을 시작하지 못했습니다. 실행 권한과 보안 정책을 확인합니다.") from None
    if browser.version != os.environ.get("ABLESTACK_CAPTURE_BROWSER_VERSION"):
        with suppress(Error):
            browser.close()
        raise CaptureError("실제로 시작한 Chromium 버전이 다릅니다. CaptureReport를 다시 설치합니다.")
    print(console_text(f"캡처용 Chromium {browser.version} 사용", f"Using capture Chromium {browser.version}"), flush=True)
    return browser


@contextmanager
def local_playwright(timeout, choice="auto"):
    if sync_playwright is None:
        raise CaptureError("Playwright 패키지를 불러오지 못했습니다.")
    try:
        with sync_playwright() as playwright:
            browser = launch_browser(playwright.chromium, timeout, choice)
            print_application_version()
            try:
                yield PlaywrightDriver(browser, timeout)
            finally:
                with suppress(Error):
                    browser.close()
    except Error:
        raise CaptureError("Playwright를 시작하지 못했습니다. 실행 권한과 보안 정책을 확인합니다.") from None


@contextmanager
def capture_browser(timeout, choice="auto"):
    fallback = os.environ.get("ABLESTACK_PREFER_EDGE") == "true" and choice in ("auto", "edge")
    with ExitStack() as stack:
        try:
            driver = stack.enter_context(local_playwright(timeout, choice))
            if fallback:
                with driver.page({"timeout_seconds": min(timeout, 15)}):
                    if driver.script("return document.readyState;") != "complete":
                        raise DriverError("Playwright 테스트 탭 준비 실패")
        except (CaptureError, DriverError, OSError) as exc:
            if not fallback:
                if isinstance(exc, DriverError):
                    raise CaptureError("Playwright 브라우저 세션 준비에 실패했습니다.") from None
                raise
            with suppress(CaptureError, DriverError, OSError):
                stack.close()
            from edge_capture import local_edge

            print(console_text("Playwright 시작 실패. 설치된 Edge의 DevTools 대체 모드로 전환합니다.",
                               "Could not start Playwright. Switching to Edge DevTools fallback."), flush=True)
            driver = stack.enter_context(local_edge(timeout))
        yield driver


def main(argv=None):
    parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    parser.add_argument("--browser", choices=("auto", *BRANDED_BROWSERS), default="auto")
    parser.add_argument("--prepare", action="store_true")
    options, capture_args = parser.parse_known_args(argv)
    browser_factory = partial(capture_browser, choice=options.browser)
    if options.prepare:
        if capture_args:
            parser.error(console_text("--prepare와 함께 지원하지 않는 옵션입니다.",
                                      "An unsupported option was passed with --prepare."))
        try:
            with browser_factory(45):
                print(console_text("캡처에 필요한 구성 준비 완료", "Capture setup complete"))
        except (CaptureError, OSError) as exc:
            reason = console_reason(str(exc), "Check the browser installation and permissions.")
            print(f"{console_text('준비 실패:', 'Setup failed:')} {reason}", file=sys.stderr)
            return 2
        return 0
    return run_cli(capture_args, browser_factory)


if __name__ == "__main__":
    sys.exit(main())
