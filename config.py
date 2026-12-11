"""현장별 JSON을 순서가 있는 캡처 대상 목록으로 변환합니다."""
import ipaddress
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import urljoin, urlsplit

from capture_pages import WALL_DASHBOARDS, expand_pages

KINDS = {
    "cockpit": ("Cube · 호스트 콘솔", "https", 19090, "/"),
    "glue": ("Glue · 스토리지 대시보드", "https", 18443, "/"),
    "mold": ("Mold · 클라우드 대시보드", "http", 18080, "/client/"),
    "wall": ("Wall · 모니터링 대시보드", "https", 18081, "/"),
}
FIELDS = {"name", "ip", "port", "url", "login_url", "account", "selectors", "ready_text",
          "allow_untrusted_tls", "settle_seconds", "timeout_seconds", "domain", "expected_route"}
# 이전 설정 파일의 SCVM 별칭 키를 허용하고 대상 목록을 만들 때 제거합니다.
DETAIL_FIELDS = {"cockpit": {"scvm_ssh"}, "wall": {"dashboards", "vm_group"}}
SELECTORS = {"user", "password", "submit", "domain", "ready", "busy", "frame",
             "authenticated", "login_error"}
EXAMPLE_PASSWORD = "CHANGE_ME"
EVIDENCE_CATEGORIES = {"설치", "네트워크 이중화", "물리 전원 케이블 이중화", "HA(고가용성)"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def string(value, label, maximum=None):
    require(isinstance(value, str) and value.strip() and
            not any(ord(c) < 32 for c in value), f"{label} 문자열을 확인합니다.")
    if maximum:
        require(len(value) <= maximum, f"{label}은 {maximum}자 이하로 입력합니다.")
    return value


def origin(url):
    parts = urlsplit(url)
    return parts.scheme, parts.hostname, parts.port or (443 if parts.scheme == "https" else 80)


def endpoint(value):
    value = string(value, "URL")
    try:
        parts = urlsplit(value)
        port = parts.port
    except ValueError:
        raise ValueError("HTTP(S) URL의 주소와 포트를 확인합니다.") from None
    require(parts.scheme in {"http", "https"} and parts.hostname and
            parts.username is None and parts.password is None and
            port != 0 and
            not any(c.isspace() or c == chr(92) for c in value), "HTTP(S) URL과 호스트명을 확인합니다.")
    return value


def validate_wall_details(item):
    dashboards = item.get("dashboards", {})
    require(isinstance(dashboards, dict) and not set(dashboards) - WALL_DASHBOARDS.keys(),
            "Wall dashboards의 overview, hosts, vms 키를 확인합니다.")
    for key, path in dashboards.items():
        require(re.fullmatch(r"/d/[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-]+)?/?", string(path, key)),
                f"Wall {key}에 /d/UID/이름 형식의 경로를 입력합니다.")
    if "vm_group" in item:
        string(item["vm_group"], "Wall vm_group")


def host_url(kind, ip, port=None, scheme=None):
    try:
        address = ipaddress.ip_address(string(ip, "IP"))
    except ValueError:
        raise ValueError("IPv4 또는 IPv6 주소를 확인합니다.") from None
    _, default_scheme, default_port, path = KINDS[kind]
    if port is None:
        port = default_port
    host = f"[{address}]" if address.version == 6 else str(address)
    return f"{scheme or default_scheme}://{host}:{port}{path}"


def account_password(account):
    if "password_env" in account:
        value = os.environ.get(account["password_env"], "")
    else:
        value = account["password"]
    if not value or value == EXAMPLE_PASSWORD:
        raise ValueError("비밀번호 또는 password_env 환경 변수 값을 확인합니다.")
    return value


def verification_evidence(path, items):
    require(isinstance(items, list), "verification_evidence는 배열이어야 합니다.")
    entries = []
    for index, item in enumerate(items, 1):
        label = f"추가 증빙 {index}번"
        require(isinstance(item, dict) and set(item) <= {"category", "name", "png", "note"},
                f"{label} 항목의 키를 확인합니다.")
        category = string(item.get("category"), f"{label} category")
        require(category in EVIDENCE_CATEGORIES, f"{label} category를 확인합니다.")
        name = string(item.get("name"), f"{label} 검증내용", 84)
        png = Path(path).parent / string(item.get("png"), f"{label} PNG 경로")
        note = string(item["note"], f"{label} 비고", 100) if "note" in item else ""
        entries.append({"category": category, "name": name, "png": png, "note": note})
    return entries


def load(path):
    data = json.load(sys.stdin) if path == "-" else json.loads(Path(path).read_text(encoding="utf-8-sig"))
    require(isinstance(data, dict), "최상위 JSON 객체를 확인합니다.")
    mode = str(data.get("deployment_type", "")).lower()
    require(mode in {"hci", "vm", "standalone"}, "deployment_type은 hci, vm, standalone 중 하나입니다.")
    details = data.get("capture_details", False)
    require(type(details) is bool, "capture_details는 true 또는 false입니다.")
    project = string(data.get("project"), "project", 50)
    operator = string(data["operator"], "operator", 50) if "operator" in data else ""
    accounts = data.get("accounts")
    require(isinstance(accounts, dict), "accounts 객체가 필요합니다.")
    for name, a in accounts.items():
        require(isinstance(a, dict) and set(a) <= {"username", "password", "password_env"},
                f"{name} 계정 항목을 확인합니다.")
        string(a.get("username"), f"{name}.username")
        require(("password" in a) != ("password_env" in a), f"{name}에 password 또는 password_env를 지정합니다.")
        if "password_env" in a:
            string(a["password_env"], "password_env")
        else:
            require(isinstance(a["password"], str), "password는 문자열입니다.")
    hosts = data.get("hosts", [])
    require(isinstance(hosts, list) and (mode == "hci" or hosts), "VM과 Standalone에는 hosts가 한 개 이상 필요합니다.")
    services = data.get("services")
    require(isinstance(services, dict) and not (set(services) - {"mold", "glue", "wall"}), "services 키를 확인합니다.")
    wall = services.get("wall")
    wall_uses_ccvm = isinstance(wall, dict) and not (wall.keys() & {"ip", "url"})
    ccvm_ip = data.get("ccvm_ip")
    if ccvm_ip is not None and (details or wall_uses_ccvm):
        try:
            ccvm_ip = str(ipaddress.ip_address(string(ccvm_ip, "ccvm_ip")))
        except ValueError:
            raise ValueError("ccvm_ip에 CCVM IP 주소를 입력합니다.") from None
    entries = [("cockpit", h) for h in hosts]
    for kind in (("glue", "mold", "wall") if mode == "hci" else ("mold", "wall")):
        entries.append((kind, services.get(kind)))
    timeout = data.get("timeout_seconds", 45)
    require(type(timeout) is int and 3 <= timeout <= 300, "timeout_seconds 범위는 3~300입니다.")
    targets = []
    mold_host = None
    for kind, item in entries:
        fields = FIELDS | DETAIL_FIELDS.get(kind, set())
        if kind == "mold":
            fields = fields | {"scheme"}
        require(isinstance(item, dict) and not (set(item) - fields), f"{kind} 항목 또는 키를 확인합니다.")
        if details and kind == "wall":
            validate_wall_details(item)
        name = string(item.get("name", kind.upper()), "대상 이름", 42)
        account = item.get("account", kind)
        require(isinstance(account, str) and account in accounts, f"{name}의 계정 참조를 확인합니다.")
        port = item.get("port")
        if "port" in item:
            require("url" not in item, f"{name}의 포트는 url 안에 입력합니다.")
            require(type(port) is int and 1 <= port <= 65535, f"{name}의 port에 1~65535 사이의 정수를 입력합니다.")
        scheme = item.get("scheme")
        if "scheme" in item:
            require(scheme in ("http", "https") and "url" not in item,
                    "Mold의 scheme은 IP와 함께 http 또는 https로 지정합니다.")
        ip = item.get("ip")
        if kind == "wall" and wall_uses_ccvm:
            ip = ccvm_ip or mold_host
        url = endpoint(item["url"]) if "url" in item else host_url(kind, ip, port, scheme)
        if kind == "mold":
            mold_host = urlsplit(url).hostname
        login = urljoin(url, "/login") if kind == "wall" and (details or "url" not in item) else url
        if details and kind in {"cockpit", "glue", "mold"}:
            parts = urlsplit(url)
            login = parts._replace(path="/" if kind == "cockpit" else parts.path, fragment="").geturl()
        if "login_url" in item:
            login = endpoint(item["login_url"])
        require(origin(url) == origin(login), f"{name}의 url과 login_url은 동일한 사이트여야 합니다.")
        selectors = item.get("selectors", {})
        require(isinstance(selectors, dict) and set(selectors) <= SELECTORS, f"{name}의 selectors 키를 확인합니다.")
        require("frame" not in selectors or kind == "cockpit", "selectors.frame은 Cockpit에 사용합니다.")
        for value in selectors.values():
            string(value, "CSS 선택자")
        for key in ("expected_route", "domain", "ready_text"):
            if key in item:
                string(item[key], key)
        settle = item.get("settle_seconds", 2)
        require(type(settle) in (int, float) and 0 <= settle <= 60, "settle_seconds 범위는 0~60입니다.")
        target_timeout = item.get("timeout_seconds", timeout)
        require(type(target_timeout) is int and 3 <= target_timeout <= 300,
                f"{name}의 timeout_seconds 범위는 3~300입니다.")
        require(type(item.get("allow_untrusted_tls", False)) is bool, "allow_untrusted_tls는 true 또는 false입니다.")
        target = dict(item, name=name, kind=kind, url=url, login_url=login, selectors=selectors,
                      account=account, settle_seconds=settle, timeout_seconds=target_timeout)
        target.pop("scvm_ssh", None)
        targets.append(target)
    evidence = verification_evidence(path, data.get("verification_evidence", []))
    if details:
        master = data.get("master_host")
        host_names = [target["name"] for target in targets if target["kind"] == "cockpit"]
        require(not host_names or (master is not None and host_names.count(master) == 1),
                "master_host에 CCVM으로 접속할 호스트의 고유한 name을 입력합니다.")
        targets = list(expand_pages(targets, mode, master, ccvm_ip))
    return project, mode.upper(), accounts, targets, timeout, evidence, operator
