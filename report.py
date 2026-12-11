"""보고서 서식에 화면별 작업 정보와 원본 증빙 PNG를 삽입합니다."""
import struct
from copy import deepcopy
from itertools import groupby
from math import ceil
from operator import itemgetter
from pathlib import Path
from unicodedata import east_asian_width
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile

P = "http://schemas.openxmlformats.org/presentationml/2006/main"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
REL = "http://schemas.openxmlformats.org/package/2006/relationships"
CT = "http://schemas.openxmlformats.org/package/2006/content-types"
DEVICE_LABELS = {"cockpit": "Cube", "glue": "Glue", "mold": "Mold", "wall": "Wall"}
INVENTORY_TITLE = "구축 구성 및 캡처 항목"
SERVICE_NOTES = {
    "cockpit": ("Cube / 호스트 관리", "호스트 화면에 표시된 운영체제 정보와 구성 상태를 확인합니다.",
                "운영체제 정보 및 호스트 구성"),
    "glue": ("Glue / 스토리지 관리", "클러스터와 스토리지의 구성 및 상태를 확인합니다.",
             "클러스터 상태 및 스토리지 구성"),
    "mold": ("Mold / 클라우드 관리", "등록된 클라우드 자원과 운영 상태를 확인합니다.",
             "등록 자원 및 상태 지표"),
    "wall": ("Wall / 모니터링", "대시보드에 표시되는 자원 지표와 변화 추이를 확인합니다.",
             "자원별 운영 지표 및 추이"),
}
SCREEN_NOTES = {
    "cockpit": {
        "개요": ("호스트의 시스템 구성과 가동 정보를 확인합니다.", "운영체제, 하드웨어, 호스트 가동 시간"),
        "저장소": ("호스트에서 인식한 저장 장치와 파일시스템을 확인합니다.", "디스크, 마운트 지점, 사용량"),
        "네트워킹": ("호스트의 네트워크 구성과 연결을 확인합니다.", "인터페이스, IP 주소, 연결 상태"),
        "ABLESTACK": ("가상 어플라이언스와 클러스터 구성을 확인합니다.", "가상 어플라이언스, 클러스터 상태"),
    },
    "glue": {
        "대시보드": ("스토리지 클러스터의 전반적인 상태를 확인합니다.", "클러스터 상태, 용량 및 사용량"),
        "클러스터 호스트": ("클러스터에 등록된 호스트를 확인합니다.", "호스트 이름, 역할, 상태"),
        "물리 디스크": ("호스트에서 인식한 물리 디스크를 확인합니다.", "장치 이름, 장치 유형, 용량"),
        "스토리지 디바이스": ("스토리지 디바이스의 배치와 상태를 확인합니다.", "OSD ID, 소속 호스트, 상태"),
        "데이터 풀": ("클러스터에 등록된 데이터 풀을 확인합니다.", "풀 이름, 구성, 용량 사용량"),
    },
    "mold": {
        "대시보드": ("클라우드 자원의 전체 현황을 확인합니다.", "자원 수, 용량 및 사용량 지표"),
        "가상머신": ("등록된 가상머신의 구성과 상태를 확인합니다.", "VM 표시 이름, 실행 상태, 할당 자원"),
        "가상머신용 네트워크": ("가상머신에 제공하는 네트워크 구성을 확인합니다.", "네트워크 유형, 상태, CIDR"),
        "템플릿": ("등록된 가상머신 템플릿을 확인합니다.", "템플릿 이름, 준비 상태, OS 유형"),
        "요약": ("클라우드 인프라의 등록 현황을 확인합니다.", "Zone, Pod, 클러스터 및 호스트"),
        "Zone": ("등록된 Zone과 사용 상태를 확인합니다.", "Zone 이름, 네트워크 유형, 상태"),
        "물리 네트워크 목록": ("Zone에 등록된 물리 네트워크를 확인합니다.", "격리 방식, VLAN/VNI, 소속 Zone"),
        "물리 네트워크 Guest": ("물리 네트워크의 Guest 트래픽 구성을 확인합니다.", "가상 스위치 라벨, 게스트 네트워크 목록"),
        "물리 네트워크 Guest IPv6 접두사": ("Guest 트래픽의 IPv6 주소 구성을 확인합니다.", "IPv6 접두사, 할당 현황"),
        "물리 네트워크 Management": ("물리 네트워크의 관리 트래픽 구성을 확인합니다.", "네트워크 라벨, 관리 IP 범위"),
        "물리 네트워크 Public": ("물리 네트워크의 공용 트래픽 구성을 확인합니다.", "네트워크 라벨, 공용 IP 범위"),
        "물리 네트워크 Storage": ("물리 네트워크의 스토리지 트래픽 구성을 확인합니다.", "네트워크 라벨, 스토리지 IP 범위"),
        "Pod": ("Zone에 등록된 Pod를 확인합니다.", "Pod 이름, 소속 Zone, 상태"),
        "클러스터": ("클러스터의 등록 정보와 소속을 확인합니다.", "클러스터 상태, Zone, Pod"),
        "호스트": ("등록된 컴퓨트 호스트를 확인합니다.", "호스트 이름, 연결 상태, 소속 클러스터"),
        "기본 스토리지": ("등록된 기본 스토리지 풀을 확인합니다.", "풀 이름, 상태, 등록 용량"),
        "시스템VM": ("클라우드 운영을 위한 시스템 VM을 확인합니다.", "시스템 VM 유형, 실행 상태, 소속 호스트"),
    },
    "wall": {
        "종합 대시보드": ("클러스터의 운영 지표를 한 화면에서 확인합니다.", "클러스터 자원 사용량, 운영 추이"),
        "호스트 종합현황": ("호스트별 자원 사용량을 비교합니다.", "호스트별 CPU, 메모리 및 운영 추이"),
        "가상머신 종합현황": ("가상머신별 자원 사용량을 비교합니다.", "가상머신별 CPU, 메모리 및 운영 추이"),
    },
}
TERMINAL_TOPICS = {"터미널": "Cube", "SCVM 터미널": "SCVM", "CCVM 터미널": "CCVM"}
TERMINAL_DETAIL = "실행 중인 커널 버전, CloudStack 패키지, CA 인증서 패키지, Java 버전"
for prefix, uri in (("p", P), ("a", A), ("r", R)):
    ET.register_namespace(prefix, uri)


def xml(element):
    # Office가 패키지 형식 및 관계를 인식하도록 기본 네임스페이스를 지정합니다.
    for uri in (CT, REL):
        if element.tag.startswith("{" + uri + "}"):
            ET.register_namespace("", uri)
            break
    return ET.tostring(element, encoding="utf-8", xml_declaration=True)


def remove_where(parent, predicate):
    for node in list(parent):
        if predicate(node):
            parent.remove(node)


def png_dimensions(png):
    if (len(png) < 45 or not png.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
            or not png.endswith(b"\x00\x00\x00\x00IEND\xaeB\x60\x82")):
        raise ValueError("완전한 PNG 파일을 지정합니다.")
    width, height = struct.unpack(">II", png[16:24])
    if not width or not height:
        raise ValueError("PNG 이미지의 크기를 확인합니다.")
    return width, height


def fit_image(slide, png):
    # 원본 PNG 비율을 보존하면서 슬라이드 안에 맞춥니다.
    width, height = png_dimensions(png)
    frame = slide.find(f".//{{{P}}}pic/{{{P}}}spPr/{{{A}}}xfrm")
    off, size = frame.find(f"{{{A}}}off"), frame.find(f"{{{A}}}ext")
    x, y = int(off.get("x")), int(off.get("y"))
    w, h = int(size.get("cx")), int(size.get("cy"))
    scale = min(w / width, h / height)
    fit_w, fit_h = round(width * scale), round(height * scale)
    off.set("x", str(x + (w-fit_w)//2))
    off.set("y", str(y + (h-fit_h)//2))
    size.set("cx", str(fit_w))
    size.set("cy", str(fit_h))
    for crop in slide.iter(f"{{{A}}}srcRect"):
        crop.attrib.clear()


def fill_text(slide, fields):
    if "ADDRESS_LABEL" in fields and not fields["ADDRESS_LABEL"]:
        tree = slide.find(f".//{{{P}}}spTree")
        for shape in tree.findall(f"{{{P}}}sp"):
            info = shape.find(f"{{{P}}}nvSpPr/{{{P}}}cNvPr")
            if info is not None and info.get("name") in {"Address divider", "Time divider"}:
                tree.remove(shape)
    text_containers = slide.findall(f".//{{{P}}}sp") + slide.findall(f".//{{{A}}}tc")
    for shape in text_containers:
        width = shape.find(f"{{{P}}}spPr/{{{A}}}xfrm/{{{A}}}ext")
        for run in shape.iter(f"{{{A}}}r"):
            node = run.find(f"{{{A}}}t")
            name = (node.text or "")[2:-2]
            if node.text != "{{" + name + "}}" or name not in fields:
                continue
            node.text = fields[name]
            style = run.find(f"{{{A}}}rPr")
            if name in {"NAME", "TITLE", "OPERATOR", "ADDRESS"} and width is not None and style is not None and style.get("sz"):
                # 아주 긴 현장명과 IPv6 주소는 정해진 공간 안에서 줄을 바꿉니다.
                units = sum(1 if east_asian_width(c) in {"F", "W"} else 0.65 for c in node.text)
                if units:
                    max_size = int(width.attrib["cx"]) * 100 / (12700 * units)
                    minimum = {"NAME": 2000, "TITLE": 2700, "OPERATOR": 1400, "ADDRESS": 1050}[name]
                    size = int(min(int(style.get("sz")), max(minimum, max_size)))
                    style.set("sz", str(size // 50 * 50))


def screen_notes(kind, screen):
    topic, summary, detail = SERVICE_NOTES.get(kind, ("구성 화면", "구성과 운영 상태를 확인합니다.", "구성 및 상태 정보"))
    terminal = TERMINAL_TOPICS.get(screen) if kind == "cockpit" else None
    if terminal:
        return (f"{terminal} / 패키지 확인", f"{terminal} 터미널에서 시스템 환경과 패키지 설치 내역을 확인합니다.",
                TERMINAL_DETAIL)
    summary, detail = SCREEN_NOTES.get(kind, {}).get(screen, (summary, detail))
    return topic, summary, detail


def inventory_pages(devices):
    # Table dimensions match the inventory prototype in layout.pptx (pixels at 96 dpi).
    widths = (110, 194, 235, 84, 585)
    header_height = 44
    max_height = 500
    page = []
    height = header_height
    for device in devices:
        lines = max(inventory_line_count(text, width - 24) for text, width in zip(device, widths))
        row_height = min(max_height - header_height, max(44, 14 + 26 * lines))
        if page and height + row_height > max_height:
            yield page
            page = []
            height = header_height
        page.append((device, row_height))
        height += row_height
    if page:
        yield page


def inventory_line_count(text, width):
    estimated_width = 0
    for char in text:
        if east_asian_width(char) in {"F", "W"} or char in "mwMW":
            estimated_width += 20
        elif char.isdigit():
            estimated_width += 11
        else:
            estimated_width += 14 if char.isalnum() else 7
    return ceil(estimated_width / width)


def fill_inventory(slide, page):
    frame = slide.find(f".//{{{P}}}graphicFrame")
    table = frame.find(f".//{{{A}}}tbl")
    header, prototype = table.findall(f"{{{A}}}tr")
    table.remove(prototype)
    height = int(header.get("h"))
    for label, group in groupby(page, lambda item: item[0][0]):
        group = list(group)
        for index, (device, row_height) in enumerate(group):
            row = deepcopy(prototype)
            height += row_height * 9525
            row.set("h", str(row_height * 9525))
            cells = row.findall(f"{{{A}}}tc")
            values = device
            if label == "Cube" and len(group) > 1:
                if index == 0:
                    cells[0].set("rowSpan", str(len(group)))
                else:
                    cells[0].set("vMerge", "1")
                    values = ("", *device[1:])
            for cell, value in zip(cells, values):
                cell.find(f".//{{{A}}}t").text = value
            table.append(row)
    frame.find(f"{{{P}}}xfrm/{{{A}}}ext").set("cy", str(height))


def write_report(folder, project, operator, rows, stamp, evidence=(), *, mode="미기재", devices=()):
    cover = {"TITLE": f"{project} 구축 완료 보고서", "OPERATOR": operator or "미기재", "MODE": mode, "DATE": stamp}
    slides = [(1, cover, None)]
    inventory = list(inventory_pages(devices))
    for index, _ in enumerate(inventory, 1):
        fields = {"KIND": "ABLESTACK / 장비 구성", "NAME": INVENTORY_TITLE,
                  "SUBTITLE": f"{mode} 환경", "PAGE": f"{index:02d}"}
        slides.append((4, fields, None))
    for index, r in enumerate(rows, len(slides)):
        captured = r["status"] == "success"
        kind, screen = r.get("kind"), r.get("screen")
        topic, summary, detail = screen_notes(kind, screen)
        heading = f"{screen} 화면" if screen else "대상 화면"
        if kind == "cockpit" and screen in TERMINAL_TOPICS:
            heading = "터미널 접속 및 패키지 확인"
        fields = {"KIND": f"ABLESTACK / {topic}", "NAME": r["name"].replace(" · ", " "), "SUBTITLE": summary.rstrip("."),
                  "EVIDENCE_HEADING": heading, "DETAIL_LABEL": "확인 항목",
                  "DETAIL": detail, "ADDRESS_LABEL": "대상 주소", "ADDRESS": r["endpoint"],
                  "TIME_LABEL": "기록 시각", "TIME": r["time"], "PAGE": f"{index:02d}",
                  "REASON": r.get("reason", "")}
        if captured:
            slides.append((2, fields, folder / r["png"]))
        else:
            slides.append((3, fields, None))
    for index, item in enumerate(evidence, len(slides)):
        fields = {"KIND": f"ABLESTACK / {item['category']}", "NAME": item["name"], "SUBTITLE": item["note"],
                  "EVIDENCE_HEADING": "제출 증빙",
                  "DETAIL_LABEL": "현장 기록", "DETAIL": item["category"], "ADDRESS_LABEL": "",
                  "ADDRESS": "", "TIME_LABEL": "", "TIME": "", "PAGE": f"{index:02d}"}
        slides.append((2, fields, folder / item["png"]))
    path = folder / "report.pptx"
    temp = folder / "report.pptx.part"
    with ZipFile(Path(__file__).with_name("layout.pptx")) as src, ZipFile(temp, "w", ZIP_DEFLATED) as out:
        new_index = ET.fromstring(src.read("ppt/presentation.xml"))
        slide_ids = new_index.find(f"{{{P}}}sldIdLst")
        slide_ids.clear()
        rels = ET.fromstring(src.read("ppt/_rels/presentation.xml.rels"))
        remove_where(rels, lambda n: n.get("Type", "").endswith("/slide"))
        types = ET.fromstring(src.read("[Content_Types].xml"))
        remove_where(types, lambda n: n.get("PartName", "").startswith(("/ppt/slides/", "/ppt/notesSlides/")))
        for filename in src.namelist():
            if filename.startswith(("ppt/slides/", "ppt/notesSlides/", "ppt/media/")):
                continue
            if filename not in {"[Content_Types].xml", "ppt/presentation.xml",
                                "ppt/_rels/presentation.xml.rels", "docProps/app.xml"}:
                out.writestr(filename, src.read(filename))
        app = ET.fromstring(src.read("docProps/app.xml"))
        for node in app:
            if node.tag.endswith("}Slides"):
                node.text = str(len(slides))
            if node.tag.endswith("}Notes"):
                node.text = "0"
        out.writestr("docProps/app.xml", xml(app))
        for index, (layout, values, image) in enumerate(slides, 1):
            slide = ET.fromstring(src.read(f"ppt/slides/slide{layout}.xml"))
            fill_text(slide, values)
            if layout == 4:
                fill_inventory(slide, inventory[index - 2])
            links = ET.fromstring(src.read(f"ppt/slides/_rels/slide{layout}.xml.rels"))
            remove_where(links, lambda n: n.get("Type", "").endswith("/notesSlide"))
            if image is not None:
                png = image.read_bytes()
                fit_image(slide, png)
                part = f"ppt/media/capture{index}.png"
                out.writestr(part, png, compress_type=0)
                for link in links:
                    if link.get("Type", "").endswith("/image"):
                        link.set("Target", "/" + part)
            part = f"ppt/slides/slide{index}.xml"
            rid = f"rCapture{index}"
            ET.SubElement(slide_ids, f"{{{P}}}sldId", {"id": str(255 + index), f"{{{R}}}id": rid})
            ET.SubElement(rels, f"{{{REL}}}Relationship", {"Type": R + "/slide", "Target": "/" + part, "Id": rid})
            ET.SubElement(types, f"{{{CT}}}Override", {"PartName": "/" + part,
                          "ContentType": "application/vnd.openxmlformats-officedocument.presentationml.slide+xml"})
            out.writestr(part, xml(slide))
            out.writestr(f"ppt/slides/_rels/slide{index}.xml.rels", xml(links))
        out.writestr("ppt/presentation.xml", xml(new_index))
        out.writestr("ppt/_rels/presentation.xml.rels", xml(rels))
        out.writestr("[Content_Types].xml", xml(types))
    temp.replace(path)
    return path
