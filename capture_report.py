#!/usr/bin/env python3
"""사용자가 입력한 JSON으로 화면을 캡처하고 완료 보고서를 작성합니다."""
import argparse
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from itertools import groupby
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit
from uuid import uuid4

from browser import (PHYSICAL_NETWORK_LINKS, TRAFFIC_TABLE_READY, CaptureError, DriverError,
                     authenticate, capture_page, list_traffic_types, local_driver, target_route_ready)
from capture_pages import physical_network_pages, physical_traffic_pages
from config import KINDS, account_password, load, origin, string
from console_text import console_name, console_reason, console_text
from report import DEVICE_LABELS, png_dimensions, write_report
from word_report import write_word_report

KST = timezone(timedelta(hours=9))
SCREENSHOT_PREFIX = {"glue": "Glue", "mold": "Mold", "wall": "Wall"}


def timestamp():
    return datetime.now(KST).strftime("%Y-%m-%d %H:%M:%S KST")


def filename_component(value):
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "-", "".join(value.split())).strip("-.") or "화면"


def report_endpoint(url):
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}"


def collect_evidence(entries, folder=None):
    rows = []
    for index, item in enumerate(entries, 1):
        try:
            image = item["png"].read_bytes()
            png_dimensions(image)
        except (OSError, ValueError):
            raise ValueError(console_text(f"추가 증빙 {index}번의 PNG 파일을 확인합니다.",
                                          f"Check the PNG for additional evidence item {index}.")) from None
        if folder is not None:
            relative = f"evidence/{index:03}.png"
            (folder / relative).write_bytes(image)
            rows.append({**item, "png": relative})
    return rows


def failure_reason(error):
    if not isinstance(error, DriverError):
        return str(error)
    return {
        "timeout": "브라우저 응답 시간 초과. 연결과 대기 시간을 확인합니다.",
        "insecure certificate": "접속 오류. 관리 PC의 인증서 신뢰 설정을 확인합니다.",
        "session not created": "브라우저 시작 실패. Chrome과 ChromeDriver 버전 및 경로를 확인합니다.",
    }.get(str(error), f"브라우저 오류({error}). 브라우저 버전, 접속 주소와 선택자를 확인합니다.")


def capture_target(driver, target, folder, prefix, login_error):
    base_row = {"name": target["name"], "service": KINDS[target["kind"]][0], "kind": target["kind"],
                "endpoint": report_endpoint(target["url"]), "service_health": "unverified"}
    if "capture_label" in target:
        base_row["screen"] = target["capture_label"]
    label = filename_component(target.get("filename_label", target.get("capture_label", target["name"])))
    list_page = None
    number = None
    networks = {} if target.get("discover_physical_networks") else None
    while True:
        error = login_error
        images = []
        if error is None:
            try:
                images, list_page = capture_page(driver, target, list_page)
                for image in images:
                    png_dimensions(image)
                if networks is not None:
                    for network_id, name in driver.script(PHYSICAL_NETWORK_LINKS, "mold"):
                        networks.setdefault(network_id, name)
            except (CaptureError, DriverError, ValueError) as exc:
                error = failure_reason(exc)

        has_next = list_page is not None and list_page["hasNext"]
        split = len(images) > 1
        if number is None and (has_next or split):
            number = list_page["page"] if list_page is not None else 1
        row = dict(base_row, time=timestamp())
        suffix = ""
        if number is not None:
            row.update(name=f"{row['name']} ({number}페이지)", page=number)
            suffix = f"-{number:02d}"
        if error is not None:
            yield dict(row, status="failed", reason=error)
            break

        sections = ("상단", "하단") if split else ("",)
        for section, image in zip(sections, images):
            section_row = dict(row)
            section_suffix = ""
            if section:
                section_row.update(name=f"{row['name']} {section}", section=section)
                section_suffix = f"-{section}"
            path = folder / "screenshots" / f"{prefix}-{label}{suffix}{section_suffix}.png"
            path.write_bytes(image)
            yield dict(section_row, status="success", png=path.relative_to(folder).as_posix())
        if not has_next:
            break
        number = list_page["page"] + 1

    for network in physical_network_pages(target, networks or {}):
        try:
            types = list_traffic_types(driver, network)
        except (CaptureError, DriverError) as exc:
            yield from capture_target(driver, network, folder, prefix, failure_reason(exc))
            continue
        for screen in physical_traffic_pages(network, types):
            yield from capture_target(driver, screen, folder, prefix, None)
            if screen["traffic_type"] != "Guest":
                continue
            try:
                ipv6_visible = (target_route_ready(driver, screen) and
                                driver.script(TRAFFIC_TABLE_READY, "mold", None, "Guest", 1))
            except (CaptureError, DriverError):
                ipv6_visible = False
            if ipv6_visible:
                ipv6 = dict(screen, name=screen["name"] + " · IPv6 접두사",
                            capture_label="물리 네트워크 Guest IPv6 접두사", traffic_table=1,
                            filename_label=screen["filename_label"] + "-IPv6접두사")
                yield from capture_target(driver, ipv6, folder, prefix, None)


def collect_targets(driver, targets, accounts, folder, startup_error):
    rows = []
    devices = []
    indexed_targets = enumerate(targets, 1)
    groups = groupby(indexed_targets, key=lambda entry: entry[1].get("session_group", entry[0]))
    for group_number, (_, entries) in enumerate(groups, 1):
        group = list(entries)
        _, first = group[0]
        group_start = len(rows)
        prefix = SCREENSHOT_PREFIX.get(first["kind"], f"Cube#{group_number}")
        login_error = startup_error
        with ExitStack() as session:
            if login_error is None:
                try:
                    account = accounts[first["account"]]
                    password = account_password(account)
                    session.enter_context(driver.page(first))
                    authenticate(driver, first, account["username"], password)
                except (CaptureError, DriverError, ValueError) as exc:
                    login_error = failure_reason(exc)
            for index, target in group:
                for row in capture_target(driver, target, folder, prefix, login_error):
                    rows.append(row)
                    message = (console_text("캡처 완료", "Captured") if row["status"] == "success"
                               else console_reason(row["reason"], "Capture failed. See results.json for details."))
                    print(f"[{index}/{len(targets)}] {console_name(row)}  {message}", flush=True)
        screens = dict.fromkeys(row.get("screen", "기본 화면") for row in rows[group_start:]
                                if row["status"] == "success")
        _, host, port = origin(first["url"])
        devices.append((DEVICE_LABELS[first["kind"]], first.get("device_name", first["name"]),
                        host, str(port), ", ".join(screens) or "첨부된 화면 없음"))
    return rows, devices


def main(argv=None, browser_factory=local_driver):
    parser = argparse.ArgumentParser(description=console_text(__doc__, "Capture screens and create an ABLESTACK report."))
    parser.add_argument("config", help=console_text("현장 설정 JSON", "Site configuration JSON"))
    parser.add_argument("--check", action="store_true",
                        help=console_text("접속 없이 설정과 캡처 목록 확인", "Validate configuration and list targets without connecting"))
    parser.add_argument("--out", type=Path, default=Path("output"), help=console_text("결과 디렉터리", "Results directory"))
    parser.add_argument("--operator", help=console_text("이번 보고서의 작업자", "Operator for this report"))
    args = parser.parse_args(argv)
    project, mode, accounts, targets, timeout, evidence, operator = load(args.config)
    if args.operator is not None:
        operator = string(args.operator, console_text("작업자 이름", "operator name"), 50)
    print(console_text(f"{project} / {mode} / 캡처 대상 {len(targets)}개",
                       f"{project} / {mode} / {len(targets)} capture targets"))
    for index, target in enumerate(targets, 1):
        print(f"  {index:02}  {console_name(target)}  {target['kind']}  {report_endpoint(target['url'])}")
    if args.check:
        collect_evidence(evidence)
        if evidence:
            print(console_text(f"  현장 증빙 {len(evidence)}건", f"  {len(evidence)} additional evidence items"))
        return 0
    os.umask(0o077)
    folder = args.out / (datetime.now(KST).strftime("%Y%m%d-%H%M%S-") + uuid4().hex[:8])
    (folder / "screenshots").mkdir(parents=True)
    if evidence:
        (folder / "evidence").mkdir()
    evidence_rows = collect_evidence(evidence, folder)
    with ExitStack() as stack:
        driver = None
        try:
            driver = stack.enter_context(browser_factory(timeout))
            startup_error = None
        except (CaptureError, OSError) as exc:
            startup_error = str(exc) if isinstance(exc, CaptureError) else "브라우저 실행 권한과 경로를 확인합니다."
        rows, devices = collect_targets(driver, targets, accounts, folder, startup_error)
    stamp = timestamp()
    result = {"project": project, "deployment_type": mode, "generated": stamp, "targets": rows}
    if operator:
        result["operator"] = operator
    if evidence_rows:
        result["verification_evidence"] = evidence_rows
    (folder / "results.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    result_file = write_report(folder, project, operator, rows, stamp, evidence_rows, mode=mode, devices=devices)
    word_file = write_word_report(folder, project, operator, mode, rows, stamp, devices, evidence_rows)
    print(word_file.resolve())
    print(result_file.resolve())
    return int(any(r["status"] != "success" for r in rows))


def run_cli(argv=None, browser_factory=local_driver):
    try:
        return main(argv, browser_factory)
    except (ValueError, OSError) as exc:
        reason = console_reason(str(exc), "Check the configuration JSON and its file paths.")
        print(f"{console_text('실행 오류:', 'Error:')} {reason}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(run_cli())
