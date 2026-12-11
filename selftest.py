#!/usr/bin/env python3
"""로컬 시험 페이지와 실제 브라우저로 로그인, 캡처, PPTX 생성을 검증합니다."""
import argparse
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import socket
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4
from xml.etree import ElementTree as ET
from zipfile import ZipFile
import zlib

NAMES = {"cube1": "Cube 01", "cube2": "Cube 02", "cube3": "Cube 03",
         "glue": "Glue", "mold": "Mold", "wall": "Wall"}
TEST_HEADER = "ABLESTACK 구성 정보 및 기능 테스트"
INVENTORY_COLUMNS = ["구성 요소", "장비명", "IP", "포트", "캡처 항목"]
MARKERS = {
    "cockpit": '<p id="system_information_os_text">운영체제 상태 표시 완료</p>',
    "glue": '<div id="test-glue">스토리지 상태 표시 완료</div>',
    "mold": '<div class="dashboard-card">클라우드 상태 표시 완료</div>',
    "wall": '<article data-testid="Panel content"><h2>호스트 현황</h2><canvas width="544" height="145"></canvas></article>',
}
READY_RGB = (19, 108, 74)
STYLE = """body{margin:0;background:#eef4f6;color:#153549;font:23px sans-serif}
header{padding:28px 5%;background:#163b50;color:white}main{margin:5% 8%;padding:40px;background:white}
h1{font-size:42px}label{display:block;margin:15px}iframe{position:fixed;inset:0;width:100%;height:100%;border:0}
#complete{position:fixed;left:0;top:0;width:24px;height:24px;background:rgb(19,108,74)}"""
TERMINAL_FIXTURE = r"""
<div id="mount"><div class="xterm" style="height:360px">
<canvas width="720" height="360"></canvas><textarea class="xterm-helper-textarea"></textarea>
</div></div>
<script>
const mount = document.getElementById('mount'), terminal = mount.firstElementChild;
const input = terminal.querySelector('textarea'), canvas = terminal.querySelector('canvas');
let output = ['[test@cube ~]$'], command = '';
const rows = new URLSearchParams(location.search).has('legacy') ? terminal.appendChild(document.createElement('div')) : null;
function renderText() {
  if (!rows) return;
  rows.className = 'xterm-rows';
  rows.hidden = true;
  rows.replaceChildren(...output.map(text => {
    const row = document.createElement('div');
    row.textContent = text;
    return row;
  }));
}
renderText();
const buffer = { viewportY: 0, getLine: index => index < output.length
  ? {translateToString: () => output[index]} : undefined };
const xterm = {element: terminal, rows: 24, buffer: {active: buffer}};
// Cockpit's older React component stores xterm in state. The canvas has no DOM text rows.
mount.__reactFiber$selftest = {return: {stateNode: {state: {terminal: xterm}}}};
input.addEventListener('paste', event => { command = event.clipboardData.getData('text/plain'); });
input.addEventListener('keydown', event => {
  if (event.key !== 'Enter') return;
  const token = /'ABLESTACK-' '([a-f0-9]{12})'/.exec(command)?.[1];
  const alias = new URLSearchParams(location.search).get('ssh');
  const validAlias = alias ? command.includes('ConnectTimeout=10 ' + alias + ' ') : !command.includes('ssh -T');
  const lines = ['$ uname -r', '$ aspkg -qa | grep cloudstack', '$ aspkg -qa | grep ca-certificate', '$ java --version'];
  if (!token || !validAlias || !lines.every(line => command.includes(line.slice(2)))) return;
  const drawing = canvas.getContext('2d');
  drawing.fillStyle = 'rgb(19,108,74)';
  drawing.fillRect(0, 0, canvas.width, canvas.height);
  drawing.fillStyle = 'white';
  drawing.font = '20px monospace';
  lines.forEach((line, index) => drawing.fillText(line, 24, 38 + index * 30));
  output = [...lines, 'ABLESTACK-' + token + ':0'];
  renderText();
});
</script>
"""
COCKPIT_TERMINAL_MENU = """
<nav>
<a href="/system/terminal?ssh=&menu=1">Cube</a>
<a href="/system/terminal?ssh=scvm1&menu=1">SCVM</a>
<a href="/system/terminal?ssh=ccvm&menu=1">CCVM</a>
<a href="/system/terminal?ssh=&menu=blank">Cube with uninitialized menu frame</a>
</nav>
<script>
document.querySelector('nav').addEventListener('click', event => {
  const url = new URL(event.target.href);
  event.preventDefault();
  history.pushState(null, '', url);
  const frame = document.createElement('iframe');
  frame.name = 'cockpit1:localhost/system/terminal';
  frame.className = 'container-frame';
  frame.src = '/cockpit/@localhost/system/terminal.html' + url.search;
  // The driver's frame context must work without a child document in the shell probe.
  Object.defineProperty(frame, 'contentDocument', {get: () => null});
  document.body.append(frame);
});
</script>
"""


def handler_for(password, token):
    class Demo(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def html(self, body):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write((f'<!doctype html><html lang="ko"><meta charset="utf-8">'
                              f'<title>{TEST_HEADER}</title><style>{STYLE}</style>{body}</html>').encode())

        def redirect(self, url, cookie=None):
            self.send_response(303)
            if cookie:
                self.send_header("Set-Cookie", cookie)
            self.send_header("Location", url)
            self.end_headers()

        def do_GET(self):
            parts = urlsplit(self.path)
            query = parse_qs(parts.query)
            if parts.path in {"/terminal-menu-test", "/system"}:
                self.html(COCKPIT_TERMINAL_MENU)
                return
            if parts.path == "/system/terminal":
                if query.get("menu") == ["1"]:
                    self.html("Open the terminal from the Cockpit menu.")
                    return
                if query.get("menu") == ["blank"]:
                    self.html('<iframe src="/cockpit/@localhost/system/terminal.html?legacy=1"></iframe>')
                    return
            if parts.path in {"/system/terminal", "/terminal/frame"}:
                child = "/terminal/frame" if parts.path == "/system/terminal" else "/terminal/screen"
                self.html(f'<iframe src="{child}?{escape(parts.query)}"></iframe>')
                return
            if parts.path in {"/terminal/screen", "/cockpit/@localhost/system/terminal.html"}:
                self.html("Terminal frame opened." if query.get("menu") == ["blank"] else TERMINAL_FIXTURE)
                return
            route = parts.path.strip("/").split("/")
            if len(route) != 2 or route[0] not in NAMES:
                self.send_error(404)
                return
            service, page = route
            cockpit = service.startswith("cube")
            if self.headers.get("Cookie") != f"demo={token}":
                self.login(service, cockpit, "failed" in parse_qs(parts.query))
                return
            if page == "landing":
                self.html(f'<header>{TEST_HEADER}</header><main>인증 완료</main>')
                return
            if cockpit and page in {"view", "stalled", "ablestack", "standalone"}:
                # 상위 문서의 미리보기는 캡처 대상으로 지정한 프레임의 준비를 대신할 수 없습니다.
                self.html(f'<iframe id="dashboard" src="/{service}/frame-{page}"></iframe>'
                          '<p id="system_information_os_text">상위 문서 미리보기</p>')
                return
            self.dashboard(service, cockpit, page)

        def login(self, service, cockpit, failed):
            user, secret, submit = ("login-user-input", "login-password-input", "login-button") if cockpit else (
                "username", "pw", "submit")
            error = '<p id="login-error-message">로그인 실패</p>' if failed else ""
            domain = '<label>도메인 <input id="realm" name="domain"></label>' if service == "mold" else ""
            async_login = """
<script>
document.querySelector('form').onsubmit = function(event) {
  event.preventDefault();
  const data = new URLSearchParams(new FormData(this));
  this.style.visibility = 'hidden';
  setTimeout(async () => {
    const response = await fetch(this.action, {method: 'POST', body: data});
    location.assign(response.url);
  }, 900);
};
</script>
""" if service == "wall" else ""
            self.html(f'<main>{error}<form method="post" action="/{service}/login">'
                      f'<label>아이디 <input id="{user}" name="username" type="text"></label>'
                      f'<label>비밀번호 <input id="{secret}" name="password" type="password"></label>'
                      f'{domain}<button id="{submit}" type="submit">로그인</button></form></main>{async_login}')

        def dashboard(self, service, cockpit, page):
            marker = MARKERS["cockpit" if cockpit else service]
            name = escape(NAMES[service])
            if page == "frame-stalled":
                self.html(f'<header>{name}</header><main style="margin-top:200vh">{marker}</main>')
                return
            placeholder = ('<article data-testid="Panel content">패널 로딩 중</article>' if service == "wall"
                           else '<span aria-busy="true">상태 로딩 중</span>')
            if service == "wall" and page == "text":
                placeholder = ('<div class="css-demo-panel-loading-bar-container"><div>불러오는 중</div></div>'
                               '<article data-testid="data-testid Panel content">호스트 현황</article>')
                marker = ('<article data-testid="data-testid Panel content"><h2>호스트 현황</h2>'
                          '<div data-testid="data-testid Panel data error message">No data</div></article>')
            if page in {"frame-ablestack", "frame-standalone"}:
                # 현재 main.html과 showRibbon()의 초기 안내 및 갱신 뒤 DOM을 재현합니다.
                placeholder = '<div id="main-ribbon-description"><p>가상어플라이언스 상태를 확인 중입니다.</p></div>'
                if page == "frame-ablestack":
                    placeholder += '<div id="cccs-status">Health Err</div>'
                marker = '<div id="main-ribbon-description">가상어플라이언스 상태 요약 표시 완료</div>'
            self.html(f'<header>{TEST_HEADER}</header><main><h1>{name}</h1>'
                      f'<div id="dashboard-content">{placeholder}</div>'
                      '<p>이 화면은 보고서 서식 확인에 사용합니다.</p></main>'
                      '<script>setTimeout(() => {'
                      'document.querySelector("#dashboard-content").innerHTML = '
                      f'{json.dumps(marker + "<i id=complete></i>", ensure_ascii=False)};'
                      'const chart = document.querySelector("canvas");'
                      'if (chart) {'
                      ' const ctx = chart.getContext("2d"); ctx.strokeStyle = "#25845d"; ctx.lineWidth = 4;'
                      ' ctx.beginPath(); ctx.moveTo(12,120); ctx.lineTo(130,70); ctx.lineTo(252,95);'
                      ' ctx.lineTo(378,45); ctx.lineTo(517,24); ctx.stroke(); }'
                      '}, 900);</script>')

        def do_POST(self):
            service = urlsplit(self.path).path.strip("/").split("/")[0]
            data = parse_qs(self.rfile.read(int(self.headers.get("Content-Length", "0"))).decode())
            good = (data.get("username") == ["demo"] and data.get("password") == [password] and
                    (service != "mold" or data.get("domain") == ["test"]))
            if good:
                self.redirect(f"/{service}/landing", f"demo={token}; HttpOnly; SameSite=Strict; Path=/{service}/")
            else:
                self.redirect(f"/{service}/login?failed=1")

    return Demo


def first_pixel(image):
    """시험 페이지 좌상단의 준비 표시를 PNG의 첫 픽셀에서 확인합니다."""
    depth, color = image[24:26]
    if depth != 8 or color not in {2, 6}:
        raise AssertionError("시험 PNG의 픽셀 형식을 확인합니다.")
    data = bytearray()
    i = 8
    while i < len(image):
        size, chunk = struct.unpack(">I4s", image[i:i+8])
        if chunk == b"IDAT":
            data.extend(image[i+8:i+8+size])
        i += size + 12
    return tuple(zlib.decompress(data)[1:4])


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def verify_run(folder, expected, secret_values, with_evidence):
    result = (folder / "results.json").read_text(encoding="utf-8")
    data = json.loads(result)
    rows = data["targets"]
    check(len(rows) == len(expected), "결과 대상 수가 다릅니다.")
    good = 0
    for row, (name, reason) in zip(rows, expected):
        check(row["name"] == name and row["time"].endswith("KST"), f"{name} 결과 또는 시각 누락")
        check(row["service_health"] == "unverified", f"{name} 서비스 상태와 캡처 상태 혼용")
        if reason:
            check(row["status"] == "failed" and re.search(reason, row["reason"]) and "png" not in row,
                  f"{name} 실패 사유 불일치")
        else:
            check(row["status"] == "success", f"{name} 캡처 실패")
            good += 1
            image = (folder / row["png"]).read_bytes()
            check(first_pixel(image) == READY_RGB, f"{name} 로딩 완료 전에 캡처함")

    check(len(list((folder / "screenshots").glob("*.png"))) == good, "원본 PNG 수 불일치")
    check(all(secret not in result for secret in secret_values), "results.json에 인증 정보가 포함됨")
    ns = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main",
          "p": "http://schemas.openxmlformats.org/presentationml/2006/main"}
    with ZipFile(folder / "report.pptx") as deck:
        check(deck.testzip() is None, "PPTX 압축 검사 실패")
        slides = [name for name in deck.namelist() if re.fullmatch(r"ppt/slides/slide[0-9]+.xml", name)]
        media = [name for name in deck.namelist() if re.fullmatch(r"ppt/media/capture[0-9]+.png", name)]
        check(len(slides) == len(rows) + 2 + with_evidence, "PPTX 장수 불일치")
        check(len(media) == good + with_evidence, "PPTX 내 이미지 수 불일치")
        for name in deck.namelist():
            if name.endswith((".xml", ".rels")):
                contents = deck.read(name).decode("utf-8-sig")
                check(all(secret not in contents for secret in secret_values), "PPTX에 인증 정보가 포함됨")
        for index, filename in enumerate(slides, 1):
            slide = ET.fromstring(deck.read(filename))
            copy = "\n".join(t.text or "" for t in slide.findall(".//a:t", ns))
            check(not any(text in copy for text in ("16. 구성 완료", "자동 캡처", "캡처 성공", "서비스 상태 담당자 확인", "{{")),
                  "보고서에 이전 문구 또는 자리표시자가 남음")
            check("작업 결과" not in copy.splitlines() and not re.search(r"^그림 \d+\.", copy, re.MULTILINE),
                  "PPTX 하단에 그림 캡션 또는 작업 결과가 남음")
            if index == 1:
                check(all(text in copy for text in (data["project"] + " 구축 완료 보고서",
                                                    "작업자", data.get("operator", "미기재"), "구성 유형",
                                                    data["deployment_type"], "작성 시각", data["generated"])),
                      "보고서 표지 정보 누락")
                check(slide.find(".//a:tbl", ns) is not None, "PPTX 표지에 편집 가능한 작성 정보 표 누락")
            elif index == 2:
                check("구축 구성 및 캡처 항목" in copy.splitlines(), "PPTX 두 번째 장에 구성 요약 제목 누락")
                table = slide.find(".//a:tbl", ns)
                check(table is not None, "PPTX 구성 요약에 편집 가능한 표 누락")
                pptx_inventory = [["".join(node.text or "" for node in cell.findall(".//a:t", ns))
                                   for cell in line.findall("a:tc", ns)] for line in table.findall("a:tr", ns)]
                merged = [line.find("a:tc", ns) for values, line in
                          zip(pptx_inventory[1:], table.findall("a:tr", ns)[1:]) if values[0] in {"Cube", ""}]
                if len(merged) > 1:
                    check(merged[0].get("rowSpan") == str(len(merged))
                          and all(cell.get("vMerge") == "1" for cell in merged[1:]), "PPTX Cube 셀 병합 오류")
            elif index <= len(rows) + 2:
                check(TEST_HEADER in copy.splitlines(), "보고서 공통 머리글 누락")
                row = rows[index - 3]
                check(all(text in copy for text in (row["name"].replace(" · ", " "), row["endpoint"], row["time"], "확인 항목")),
                      "상세 제목, 메타데이터 또는 확인 항목 누락")
                if row["status"] == "failed":
                    check(row["reason"] in copy, "PPTX에 실패 사유 누락")
                    continue
            else:
                row = data["verification_evidence"][0]
                check(all(text in copy for text in (row["category"], "현장 기록", row["note"])), "추가 증빙 문구 누락")
            if index > 2:
                original = (folder / row["png"]).read_bytes()
                check(deck.read(f"ppt/media/capture{index}.png") == original, "PPTX에 원본 PNG 누락")
                width, height = struct.unpack(">II", original[16:24])
                size = slide.find(".//p:pic/p:spPr/a:xfrm/a:ext", ns)
                check(abs(int(size.attrib["cx"]) / int(size.attrib["cy"]) - width / height) < 0.0001,
                      "PPTX 이미지 비율 불일치")
    check(pptx_inventory == verify_word_report(folder, data, secret_values), "Word와 PPTX 구성 요약 표 불일치")


def verify_word_report(folder, data, secret_values):
    word = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with ZipFile(folder / "report.docx") as report:
        check(report.testzip() is None, "Word 보고서 압축 검사 실패")
        body = ET.fromstring(report.read("word/document.xml"))
        def text(paragraph):
            return "".join(element.text or "" for element in paragraph.iter(word + "t"))

        main = body.find(word + "body")
        paragraphs = [text(node) for node in main.findall(word + "p")]
        copy = "\n".join(paragraphs)
        check([value for value in paragraphs if value][:2] == [data["project"] + " 구축 완료 보고서", TEST_HEADER],
              "Word 보고서 표지 또는 본문 제목 불일치")
        check(not any(label in copy for label in ("대상 주소", "기록 시각", "현장에서 직접 수행합니다.")),
              "Word 보고서에 이전 안내문 또는 이미지별 메타데이터가 남음")
        cover, summary = main.findall(word + "tbl")
        cover_fields = [[text(cell) for cell in row.findall(word + "tc")] for row in cover.findall(word + "tr")]
        check(cover_fields == [["작업자", data.get("operator", "미기재")],
                               ["구성 유형", data["deployment_type"]], ["작성 시각", data["generated"]]],
              "Word 보고서 표지의 작성 정보 누락")
        first_header = main.find(f"{word}sectPr/{word}headerReference[@{word}type='first']")
        check(first_header is not None, "Word 보고서 첫 페이지 배경 누락")
        table_rows = summary.findall(word + "tr")
        cells = [[text(cell) for cell in row.findall(word + "tc")] for row in table_rows]
        check(cells[0] == INVENTORY_COLUMNS, "Word 구성 요약의 열 불일치")
        labels = [row[0] for row in cells[1:]]
        check(labels.count("Cube") == int(any(row["kind"] == "cockpit" for row in data["targets"])),
              "Word 구성 요약의 Cube 셀 병합 또는 표시 오류")
        inventory = text(summary)
        check(all(secret not in copy and secret not in inventory for secret in secret_values),
              "Word 보고서에 인증 정보가 포함됨")
        check(("Glue" in labels) == (data["deployment_type"] == "HCI"), "Word 보고서의 Glue 표시 조건 불일치")
        check("SCVM" not in labels, "SCVM이 구성 요소 행에 표시됨")
        addresses = {(host, port) for _, _, host, port, _ in cells[1:]}
        expected_media = set()
        captions = []
        for index, row in enumerate(data["targets"] + data.get("verification_evidence", []), 1):
            heading = row["name"].replace(" · ", " ") if "endpoint" in row else row["name"]
            check(heading in copy, "Word 보고서 화면 제목 누락")
            if "endpoint" in row:
                endpoint = urlsplit(row["endpoint"])
                port = endpoint.port or (443 if endpoint.scheme == "https" else 80)
                check((endpoint.hostname, str(port)) in addresses, "Word 구성 요약에 대상 IP 또는 포트 누락")
            for key in ("reason", "category", "note"):
                if row.get(key):
                    check(row[key] in copy, f"Word 보고서의 {key} 누락")
            if "png" in row:
                captions.append(f"<그림 {len(captions) + 1}> {heading}")
                part = f"word/media/capture{index}.png"
                expected_media.add(part)
                check(report.read(part) == (folder / row["png"]).read_bytes(), "Word 보고서의 원본 PNG 불일치")
        check([line for line in paragraphs if line.startswith("<그림 ")] == captions, "Word 그림 캡션 또는 번호 불일치")
        check({part for part in report.namelist() if part.startswith("word/media/capture")} == expected_media,
              "Word 보고서의 PNG 목록 불일치")
        return cells


def scenario_config(case, base, secret, token, unreachable):
    def target(key):
        row = {"name": NAMES[key], "url": f"{base}/{key}/view",
               "login_url": f"{base}/{key}/login", "account": "demo", "settle_seconds": 0}
        if key.startswith("cube"):
            row["selectors"] = {"frame": "#dashboard"}
            if key == "cube2" and case != "hci-errors":
                menu = "standalone" if case == "standalone" else "ablestack"
                row["url"] = f"{base}/{key}/{menu}"
            else:
                row["ready_text"] = "운영체제 상태 표시 완료"
        return row

    mode = case if case in {"vm", "standalone"} else "hci"
    keys = ["cube1", "cube2", "cube3"] if mode == "hci" else ["cube1", "cube2"]
    if case == "hci-dashboards":
        keys = []
    services = (["glue"] if mode == "hci" else []) + ["mold", "wall"]
    config = {"project": f"로컬 기능 시험 ({case})", "operator": "예시 작업자",
              "deployment_type": mode, "timeout_seconds": 8,
              "accounts": {"demo": {"username": "demo", "password": secret},
                           "bad": {"username": "demo", "password": "wrong"}},
              "hosts": [target(key) for key in keys],
              "services": {key: target(key) for key in services}}
    reasons = {}
    config["services"]["mold"].update(domain="test", selectors={"domain": "#realm"})
    wall_page = "text" if case == "vm" else "view"
    config["services"]["wall"].update(url=f"{base}/wall/{wall_page}?token={token}#target-panel",
                                      expected_route=f"/{wall_page}#target-panel", ready_text="호스트 현황")
    if "glue" in services:
        config["services"]["glue"]["selectors"] = {"ready": "#test-glue"}
    if case == "hci-auth-failure":
        config["hosts"][1]["account"] = "bad"
        reasons["cube2"] = "인증 실패"
    if case == "hci-errors":
        config["hosts"][0].update(url=unreachable, login_url=unreachable)
        config["hosts"][1].update(url=f"{base}/cube2/stalled", timeout_seconds=3)
        del config["hosts"][1]["ready_text"]
        # 연결이 성립하지 않는 동안 브라우저 자체의 대기 시간이 먼저 끝날 수 있습니다.
        reasons = {"cube1": "접속 오류|브라우저 응답 시간 초과", "cube2": "화면 로딩 시간 초과"}
    return config, [(NAMES[key], reasons.get(key)) for key in keys + services]


def verify_terminal_capture(base, playwright):
    from browser import capture_page, local_driver
    if playwright:
        from windows_capture import local_playwright
        browser_factory = local_playwright
    else:
        browser_factory = local_driver

    with browser_factory(8) as driver:
        target = {"kind": "cockpit", "login_url": base, "route": ("path", "/system/terminal"),
                  "terminal": True, "ssh": None, "selectors": {}, "settle_seconds": 0.1, "timeout_seconds": 8}
        with driver.page(target):
            driver.navigate(f"{base}/terminal-menu-test")
            url = f"{base}/system/terminal?ssh=&menu=blank"
            images, _ = capture_page(driver, dict(target, url=url))
            check(len(images) == 1 and first_pixel(images[0]) == READY_RGB, "직접 연 터미널 증빙 누락")
        with driver.page(target):
            driver.navigate(base)
            images, _ = capture_page(driver, dict(target, url=f"{base}/system/terminal"))
            check(len(images) == 1 and first_pixel(images[0]) == READY_RGB, "중첩 터미널 증빙 누락")
        with driver.page(target):
            driver.navigate(f"{base}/terminal-menu-test")
            for alias in (None, "scvm1", "ccvm"):
                url = f"{base}/system/terminal?ssh={alias or ''}&menu=1"
                images, _ = capture_page(driver, dict(target, url=url, ssh=alias))
                check(len(images) == 1 and first_pixel(images[0]) == READY_RGB, f"{alias or 'Cube'} 터미널 증빙 누락")
    print("Cube, SCVM, and CCVM terminal capture passed for direct navigation, the Cockpit menu, and nested canvas.",
          flush=True)


def main():
    cases = ["hci", "hci-auth-failure", "vm", "standalone", "hci-dashboards", "hci-errors", "terminal"]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("selftest-output"))
    parser.add_argument("--case", choices=cases, action="append", help="지정한 시나리오만 시험합니다.")
    parser.add_argument("--playwright", action="store_true", help="Windows용 Playwright 브라우저로 시험합니다.")
    args = parser.parse_args()
    entrypoint = Path(__file__).with_name("windows_capture.py" if args.playwright else "capture_report.py")
    password = uuid4().hex + '"\\한글'
    token = uuid4().hex
    secrets = [password, token, password[:32]]
    selected = args.case or cases
    run_root = args.out / uuid4().hex[:8]
    source_png = None
    with (ThreadingHTTPServer(("127.0.0.1", 0), handler_for(password, token)) as server,
          socket.socket() as unused, TemporaryDirectory() as tmp):
        unused.bind(("127.0.0.1", 0))
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_port}"
        unreachable = f"http://127.0.0.1:{unused.getsockname()[1]}/"
        try:
            for case in selected:
                if case == "terminal":
                    verify_terminal_capture(base, args.playwright)
                    continue
                config, expected = scenario_config(case, base, password, token, unreachable)
                with_evidence = case == "hci-errors" and source_png is not None
                if with_evidence:
                    config["verification_evidence"] = [{"category": "네트워크 이중화", "name": "포트 상태 화면",
                                                        "png": str(source_png), "note": "로컬 추가 증빙 시험"}]
                cfg = Path(tmp) / "demo.json"
                cfg.write_text(json.dumps(config), encoding="utf-8")
                output = run_root / case
                process = subprocess.run([sys.executable, str(entrypoint),
                                          str(cfg), "--out", str(output)], capture_output=True, text=True)
                logs = process.stdout + process.stderr
                check(all(secret not in logs for secret in secrets), "실행 로그에 인증 정보가 포함됨")
                print(logs, end="", flush=True)
                check(process.returncode == int(any(reason for _, reason in expected)), f"{case} 종료 코드 불일치")
                result = next(output.glob("*/results.json"), None)
                check(result is not None, f"{case} 결과 파일 누락")
                verify_run(result.parent, expected, secrets, with_evidence)
                source_png = next((result.parent / "screenshots").glob("*.png")).resolve()
                print(f"{case} 기능 시험 통과", flush=True)
        finally:
            server.shutdown()
            thread.join()
    print(f"전체 기능 시험 통과. 결과 {run_root.resolve()}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (AssertionError, OSError, ValueError) as exc:
        print(f"기능 시험 실패. {exc}", file=sys.stderr)
        sys.exit(1)
