"""Write an editable Word report using the bundled Office Open XML template."""
from copy import deepcopy
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

from report import A, R, REL, TERMINAL_TOPICS, png_dimensions, screen_notes, xml

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
WP = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"
DOCUMENT = "word/document.xml"
DOCUMENT_RELS = "word/_rels/document.xml.rels"
MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"


def paragraph(body, text, style="", keep_next=False):
    node = ET.SubElement(body, W + "p")
    if style or keep_next:
        properties = ET.SubElement(node, W + "pPr")
        if style:
            ET.SubElement(properties, W + "pStyle", {W + "val": style})
        if keep_next:
            ET.SubElement(properties, W + "keepNext")
    ET.SubElement(ET.SubElement(node, W + "r"), W + "t").text = text


def add_capture(body, prototype, links, package, png_path, title, index):
    png = png_path.read_bytes()
    width, height = png_dimensions(png)
    image = deepcopy(prototype)
    extent = image.find(".//" + WP + "extent")
    transform = image.find(".//" + "{" + A + "}xfrm/{" + A + "}ext")
    scale = min(int(extent.get("cx")) / width, int(extent.get("cy")) / height)
    size = {"cx": str(round(width * scale)), "cy": str(round(height * scale))}
    extent.attrib.update(size)
    transform.attrib.update(size)
    image.find(".//" + WP + "docPr").attrib.update(id=str(index), name=title, descr=title)
    relation_id = f"rCapture{index}"
    image.find(".//" + "{" + A + "}blip").set("{" + R + "}embed", relation_id)
    media = f"media/capture{index}.png"
    ET.SubElement(links, "{" + REL + "}Relationship",
                  {"Id": relation_id, "Type": R + "/image", "Target": media})
    package.writestr(f"word/{media}", png, compress_type=ZIP_STORED)
    body.append(image)


def write_word_report(folder, project, operator, mode, rows, stamp, evidence=()):
    path = folder / "report.docx"
    template = Path(__file__).with_name("layout.docx")
    temp = path.with_suffix(".docx.part")
    try:
        with ZipFile(template) as source, ZipFile(temp, "w", ZIP_DEFLATED) as package:
            document = ET.fromstring(source.read(DOCUMENT))
            document.attrib.pop(MC + "Ignorable", None)
            body = document.find(W + "body")
            image = body.find(W + "p")
            section = body.find(W + "sectPr")
            body.remove(image)
            body.remove(section)
            links = ET.fromstring(source.read(DOCUMENT_RELS))
            for link in list(links):
                if link.get("Type") == R + "/image":
                    links.remove(link)
            for name in source.namelist():
                if name not in {DOCUMENT, DOCUMENT_RELS} and not name.startswith("word/media/"):
                    package.writestr(name, source.read(name))

            paragraph(body, f"{project} 구축 완료 보고서", "Title")
            paragraph(body, f"작업자 {operator or '미기재'}", "ReportMetadata")
            paragraph(body, f"구성 유형 {mode}, 작성 시각 {stamp}", "ReportMetadata")
            paragraph(body, "ABLESTACK 구성 정보 및 기능 테스트", "Heading1")
            captured = sum(row["status"] == "success" for row in rows)
            paragraph(body, f"{mode} 환경의 관리 화면과 터미널 조회 기록을 정리했습니다. "
                            f"화면 기록 {len(rows)}건 중 {captured}건에 원본 캡처를 첨부했습니다.")
            paragraph(body, "HA(고가용성), 네트워크 이중화, 전원 이중화 등의 기능 테스트는 작업자가 "
                            "현장에서 직접 수행합니다. 시험한 항목과 결과, 관련 증빙을 이 문서에 작성하세요.")

            for index, row in enumerate(rows, 1):
                name = row["name"].replace(" · ", " ")
                success = row["status"] == "success"
                _, purpose, detail = screen_notes(row.get("kind"), row.get("screen"))
                paragraph(body, name, "Heading2")
                paragraph(body, f"{purpose} 확인 항목은 {detail}입니다.", keep_next=True)
                if row.get("kind") == "cockpit" and row.get("screen") in TERMINAL_TOPICS:
                    paragraph(body, "터미널에서는 uname -r로 커널 버전을 조회하고, aspkg로 "
                                    "CloudStack과 CA 인증서 패키지의 설치 내역을 조회합니다.", keep_next=True)
                paragraph(body, f"대상 주소 {row['endpoint']}, 기록 시각 {row['time']}",
                          "ReportMetadata", keep_next=True)
                if success:
                    add_capture(body, image, links, package, folder / row["png"], name, index)
                else:
                    paragraph(body, f"캡처에 실패했습니다. {row['reason']}")

            if evidence:
                paragraph(body, "현장 제출 증빙", "Heading1")
                for index, item in enumerate(evidence, len(rows) + 1):
                    paragraph(body, item["name"], "Heading2")
                    paragraph(body, item["category"], "ReportMetadata", keep_next=True)
                    if item["note"]:
                        paragraph(body, item["note"], keep_next=True)
                    add_capture(body, image, links, package, folder / item["png"], item["name"], index)

            body.append(section)
            package.writestr(DOCUMENT, xml(document))
            package.writestr(DOCUMENT_RELS, xml(links))
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)
    return path
