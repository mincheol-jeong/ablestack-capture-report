"""설치 상세 증빙의 화면 목록을 현장 주소로 구성합니다."""

from urllib.parse import urlencode, urlsplit


COCKPIT_PAGES = (
    ("개요", "/system", "#system_information_os_text:not(:empty), #system_uptime:not(:empty), #system-information"),
    ("저장소", "/storage", "#storage, #storage-overview, .storage-page, table, .pf-v5-c-card, .pf-v6-c-card"),
    ("네트워킹", "/network", "#networking-interfaces, #networking-graphs, #networking table"),
    ("ABLESTACK", "/ablestack", "#main-ribbon-description:not(:empty):not(:has(> p))"),
)
MOLD_LIST = ".ant-table-container, .ant-table, [role='table'], .ant-empty"
PHYSICAL_NETWORK = "/physicalnetwork"
TRAFFIC_TYPES = ("Guest", "Management", "Public", "Storage")
MOLD_PAGES = (
    ("대시보드", "", None, False),
    ("가상머신", "/vm", MOLD_LIST, True),
    ("가상머신용 네트워크", "/guestnetwork", MOLD_LIST, True),
    ("템플릿", "/template?page=1&pagesize=20", MOLD_LIST, True),
    ("요약", "/infrasummary", ".ant-card, .ant-statistic, " + MOLD_LIST, False),
    ("Zone", "/zone", MOLD_LIST, True),
    ("물리 네트워크 목록", PHYSICAL_NETWORK, MOLD_LIST, True),
    ("Pod", "/pod", MOLD_LIST, True),
    ("클러스터", "/cluster", MOLD_LIST, True),
    ("호스트", "/host", MOLD_LIST, True),
    ("기본 스토리지", "/storagepool", MOLD_LIST, True),
    ("시스템VM", "/systemvm", MOLD_LIST, True),
)
GLUE_LIST = "cd-table table, cd-table .datatable-body, ngx-datatable .datatable-body, cds-table table, table, [role='table']"
GLUE_PAGES = (
    ("대시보드", "/dashboard", None, False),
    ("클러스터 호스트", "/hosts", "cd-hosts, " + GLUE_LIST, True),
    ("물리 디스크", "/inventory", "cd-inventory, " + GLUE_LIST, True),
    ("스토리지 디바이스", "/osd", "cd-osd-list, " + GLUE_LIST, True),
    ("데이터 풀", "/pool", "cd-pool-list, " + GLUE_LIST, True),
)
WALL_DASHBOARDS = {
    "overview": ("종합 대시보드", "/d/fec03giqwtw5cf/01-eca285-ed95a9-eb8c80-ec8b9c-ebb3b4-eb939c"),
    "hosts": ("호스트 종합현황", "/d/aec03sr91pfk0f/2ead470"),
    "vms": ("가상머신 종합현황", "/d/fec03xz3etj40e/6aa8fea"),
}


def page(target, label, url, *, ready=None, route=None, terminal=False, ssh=None):
    result = dict(target, name=f"{target['name']} · {label}", capture_label=label, url=url, route=route)
    result.pop("expected_route", None)
    result.pop("ready_text", None)
    if ready:
        result["selectors"] = dict(target["selectors"], ready=ready)
    if terminal:
        result.update(terminal=True, ssh=ssh)
    return result


def cockpit_pages(target, mode, master, host_number):
    origin = urlsplit(target["url"])._replace(path="", query="", fragment="")
    for label, path, ready in COCKPIT_PAGES:
        yield page(target, label, origin._replace(path=path).geturl(), ready=ready, route=("path", path))
    path = "/system/terminal"
    url = origin._replace(path=path).geturl()
    yield page(target, "터미널", url, route=("path", path), terminal=True)
    if mode == "hci":
        alias = f"scvm{host_number}"
        screen = page(target, "SCVM 터미널", url, route=("path", path), terminal=True, ssh=alias)
        yield dict(screen, name=f"{target['name']}-{alias}-터미널", filename_label=f"{alias.upper()}-터미널")
    if target["name"] == master:
        yield page(target, "CCVM 터미널", url, route=("path", path), terminal=True, ssh="ccvm")


def hash_pages(target, pages):
    base = urlsplit(target["url"])
    for label, fragment, ready, paginate in pages:
        if not fragment:
            yield page(target, label, base._replace(fragment="").geturl())
            continue
        route = fragment.split("?", 1)[0]
        screen = page(target, label, base._replace(fragment=fragment).geturl(), ready=ready, route=("fragment", route))
        if paginate:
            screen["paginate"] = True
        if route == PHYSICAL_NETWORK and target["kind"] == "mold":
            screen["discover_physical_networks"] = True
        yield screen


def physical_network_pages(target, networks):
    base = urlsplit(target["url"])
    for number, (network_id, name) in enumerate(networks.items(), 1):
        route = f"{PHYSICAL_NETWORK}/{network_id}"
        detail_url = base._replace(fragment=f"{route}?tab=traffic.types").geturl()
        network_name = " ".join(name.split())[:42] or network_id
        screen = page(target, "물리 네트워크 트래픽 유형", detail_url, ready=MOLD_LIST, route=("traffic", route))
        screen.pop("discover_physical_networks")
        yield dict(screen, name=f"Mold · 물리 네트워크 {network_name}",
                   filename_label=f"물리네트워크-{number:02d}-{network_name}", paginate=True)


def physical_traffic_pages(network, types):
    for traffic in TRAFFIC_TYPES:
        if traffic.lower() in types:
            yield dict(network, name=f"{network['name']} · {traffic}", capture_label=f"물리 네트워크 {traffic}",
                       filename_label=f"{network['filename_label']}-{traffic}", traffic_type=traffic)


def wall_pages(target, hosts, ccvm_ip):
    base = urlsplit(target["url"])
    host_ips = []
    cube_addresses = []
    for host in hosts:
        parts = urlsplit(host["url"])
        ip = host.get("ip") or parts.hostname
        host_ips.append(ip)
        address = f"[{ip}]" if ":" in ip else ip
        cube_addresses.append(f"{address}:{parts.port or (443 if parts.scheme == 'https' else 80)}")
    host_variables = {"var-hostips": "|".join(host_ips), "var-cubeips": "|".join(cube_addresses)} if hosts else {}
    paths = target.get("dashboards", {})
    vm_group = target.get("vm_group", "$__all")
    # 이전 예시가 저장한 대시보드 경로와 그룹 조합에도 새 기본 그룹을 적용합니다.
    if paths.get("vms") == WALL_DASHBOARDS["vms"][1] and vm_group == "140":
        vm_group = "$__all"
    variables = {
        "overview": {"var-ccvmip": ccvm_ip, **host_variables, "var-job": "$__all", "var-filters": "$__all"},
        "hosts": host_variables,
        "vms": {"var-vm_group": vm_group, "var-vm": "$__all"},
    }
    for key, (label, default_path) in WALL_DASHBOARDS.items():
        path = paths.get(key, default_path)
        uid = path.split("/")[2]
        query = urlencode({"from": "now-1h", "to": "now", "timezone": "browser", **variables[key], "refresh": "15s"})
        url = base._replace(path=path, query=query, fragment="").geturl()
        yield page(target, label, url, route=("dashboard", uid))


def expand_pages(targets, mode, master, ccvm_ip):
    hosts = [target for target in targets if target["kind"] == "cockpit"]
    if ccvm_ip is None:
        ccvm_ip = urlsplit(next(t["url"] for t in targets if t["kind"] == "mold")).hostname
    host_number = 0
    for group, target in enumerate(targets):
        kind = target["kind"]
        if kind == "cockpit":
            host_number += 1
            pages = cockpit_pages(target, mode, master, host_number)
        elif kind == "mold":
            pages = hash_pages(target, MOLD_PAGES)
        elif kind == "glue":
            pages = hash_pages(target, GLUE_PAGES)
        else:
            pages = wall_pages(target, hosts, ccvm_ip)
        for screen in pages:
            yield dict(screen, session_group=group, device_name=target["name"])
