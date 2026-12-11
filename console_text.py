"""Translate console messages while preserving the labels stored in reports."""

import os
from pathlib import Path
import re


ENGLISH = os.environ.get("ABLESTACK_CONSOLE_LANGUAGE", "").strip().lower() == "en"

SCREEN_NAMES = {
    "ABLESTACK": "ABLESTACK",
    "Zone": "Zone",
    "Pod": "Pod",
    "개요": "Overview",
    "저장소": "Storage",
    "네트워킹": "Networking",
    "터미널": "Terminal",
    "CCVM 터미널": "CCVM Terminal",
    "대시보드": "Dashboard",
    "가상머신": "Virtual Machines",
    "가상머신용 네트워크": "Guest Networks",
    "템플릿": "Templates",
    "요약": "Infrastructure Summary",
    "물리 네트워크 목록": "Physical Networks",
    "클러스터": "Clusters",
    "호스트": "Hosts",
    "기본 스토리지": "Primary Storage",
    "시스템VM": "System VMs",
    "클러스터 호스트": "Cluster Hosts",
    "물리 디스크": "Physical Disks",
    "스토리지 디바이스": "Storage Devices",
    "데이터 풀": "Pools",
    "종합 대시보드": "Overview Dashboard",
    "호스트 종합현황": "Host Overview",
    "가상머신 종합현황": "VM Overview",
}

ERRORS = {
    "최상위 JSON 객체를 확인": "The configuration must be a JSON object.",
    "deployment_type은": "Choose hci, vm, or standalone for deployment_type.",
    "capture_details는": "Set capture_details to true or false.",
    "accounts 객체가 필요": "The configuration requires an accounts object.",
    "VM과 Standalone에는": "VM and Standalone configurations require at least one host.",
    "services 키를 확인": "Check the services keys: mold, wall, and glue for HCI.",
    "IPv4 또는 IPv6 주소를 확인": "Check the IPv4 or IPv6 address.",
    "HTTP(S) URL": "Check the HTTP(S) URL, host, and port.",
    "ccvm_ip에 CCVM IP": "Enter the CCVM IP address in ccvm_ip.",
    "master_host에": "Set master_host to the unique name of the host used to connect to the CCVM.",
    "allow_untrusted_tls는": "Set allow_untrusted_tls to true or false.",
    "접속 주소가 변경되었습니다.": "The login address changed. Check the configured login URL and certificate.",
    "접속 오류.": "Connection failed. Check the server certificate and the Windows trust settings.",
    "인증 실패. 계정": "Authentication failed. Check the username, password, and domain.",
    "인증 실패. 대상": "Authentication failed. The destination showed the sign-in page again.",
    "로그인 시간 초과.": "Sign-in timed out. Check the credentials, domain, and additional authentication.",
    "비밀번호 또는 password_env": "Check the password or the password_env environment variable.",
    "브라우저 응답 시간 초과.": "The browser timed out. Check connectivity and the configured timeout.",
    "브라우저 시작 실패.": "Could not start the browser. Check the browser installation.",
    "브라우저 실행 권한과 경로를": "Check the browser executable path and permissions.",
    "브라우저 PNG 응답": "Could not read the screenshot returned by the browser.",
    "브라우저 오류": "A browser command failed. Check the browser version, URL, and page selectors.",
    "화면 로딩 시간 초과.": "The page did not load in time. Check the URL, readiness condition, and timeout.",
    "Wall 대시보드 주소가 일치하지": "The Wall dashboard address did not match. Check its UID and account permissions.",
    "Wall 패널 로딩 시간 초과.": "Wall dashboard panels timed out. Check the dashboard data sources.",
    "Wall 대시보드는 열렸지만": "The Wall dashboard opened, but no rendered panels were found.",
    "Wall 화면 로딩 시간 초과.": "The Wall dashboard did not load in time.",
    "Cockpit 터미널 주소를 열지": "Could not open the Cockpit terminal route. Check the login session and terminal menu.",
    "Cockpit 터미널에 필요한 WebGL2": "The capture browser could not initialize WebGL2 for the Cockpit terminal.",
    "Cockpit 터미널 페이지는 열렸으나": "The Cockpit terminal page opened, but its input area did not render.",
    "Cockpit 터미널은 열렸으나": "The Cockpit terminal opened, but its initial shell output could not be read.",
    "Cockpit 터미널 입력 영역을": "Could not find the Cockpit terminal input. Check whether the terminal opens in Cube.",
    "Cockpit 터미널에 명령을": "Could not enter commands in the Cockpit terminal.",
    "터미널 명령 완료를": "Could not confirm that the terminal commands completed.",
    "SSH 또는 패키지 조회 실패.": "SSH or package query failed. Check the Cube SSH keys, host key, and aspkg.",
    "터미널 명령 실패.": "A terminal command failed. Check permissions for uname and aspkg on the Cube.",
    "캡처용 터미널 화면이 변경": "The terminal changed during capture.",
    "캡처용 시스템 계정을 사용할 수 없습니다.": "The capture system account is unavailable. Check the Rocky Linux RPM installation.",
    "목록 상단에서 열 제목": "The column headings are obscured at the top of the list.",
    "목록 하단에서 열 제목": "The column headings are obscured at the bottom of the list.",
    "목록 하단에 표시할 열 제목": "Could not find the column headings for the bottom of the list.",
    "목록의 첫 항목이 가려져": "The first item is obscured at the top of the list.",
    "목록의 마지막 행 또는 페이지": "The last row or page controls are obscured at the bottom of the list.",
    "목록 화면이 캡처 중에": "The list changed during capture.",
    "Mold 물리 네트워크의 트래픽 유형": "Could not read the traffic types for the Mold physical network.",
    "이 물리 네트워크에서": "The requested traffic type was not found on this physical network.",
    "캡처 중 화면이 변경": "The page changed during capture.",
    "캡처 이미지가 완전한 PNG": "The browser returned an incomplete PNG image.",
    "캡처용 Chromium을 시작하지": "Could not start the Chromium capture browser. Check permissions and browser policy.",
    "EXE에 포함된 Chromium의": "Could not find the Chromium capture browser bundled with the EXE.",
    "Chromium 다운로드 또는 실행에 실패": "Could not download or launch Chromium. Check the internet connection and proxy settings.",
    "Playwright 패키지를 불러오지": "Could not import Playwright.",
    "Playwright를 시작하지": "Could not start Playwright. Check permissions and browser policy.",
    "Playwright 브라우저 세션 준비": "Could not start a Playwright browser session.",
    "Edge 대체 실행에 사용할": "Could not find Microsoft Edge for the fallback capture mode.",
    "Edge 대체 실행에 실패": "Could not start Microsoft Edge in fallback mode. Check its permissions.",
    "Edge DevTools를 시작하지": "Could not start Edge DevTools. Check the Edge version and browser policy.",
}


def console_text(korean, english):
    return english if ENGLISH else korean


def print_application_version():
    version = Path(__file__).with_name("VERSION").read_text(encoding="ascii").strip()
    print(f"ablestack-capture-report v{version}", flush=True)


def console_name(entry):
    name = entry["name"]
    if not ENGLISH:
        return name
    if entry.get("section"):
        name = name.removesuffix(" " + entry["section"])
    if entry.get("page"):
        name = name.removesuffix(f" ({entry['page']}페이지)")
    base, separator, label = name.rpartition(" · ")
    if separator and label in SCREEN_NAMES:
        name = f"{base} - {SCREEN_NAMES[label]}"
    elif name.endswith("-터미널"):
        name = name.removesuffix("-터미널") + "-Terminal"
    elif name.startswith("Mold · 물리 네트워크 "):
        name = "Mold - Physical Network " + name.removeprefix("Mold · 물리 네트워크 ")
        name = " - ".join(name.removesuffix(" · IPv6 접두사").split(" · "))
        if entry.get("screen", "").endswith("IPv6 접두사"):
            name += " - IPv6 Prefixes"
    if entry.get("page"):
        name += f" (page {entry['page']})"
    if entry.get("section"):
        name += " top" if entry["section"] == "상단" else " bottom"
    return name


def console_reason(reason, fallback):
    if not ENGLISH or not re.search("[가-힣]", reason):
        return reason
    match = re.match(r"접속 오류\((ERR_[A-Z0-9_]+)\)", reason)
    if match:
        return f"Connection failed ({match[1]}). Check the address and network connection."
    for prefix, message in ERRORS.items():
        if reason.startswith(prefix):
            return message
    if "목록에서 다음 페이지를" in reason:
        return "Could not open the next page of the list."
    if "다음 페이지의 번호와 목록이" in reason:
        return "The page number and rows did not update after opening the next page."
    if "트래픽 유형을 열지 못했습니다." in reason:
        return "Could not open the requested traffic type."
    for browser in ("Google Chrome", "Microsoft Edge"):
        if reason.startswith(f"설치된 {browser}을 시작하지"):
            return f"Could not start {browser}. Check the Windows browser policy."
        if reason.startswith(f"{browser} 설치 경로를"):
            return f"Could not find {browser}. Install it or run with --browser auto."
    return fallback
