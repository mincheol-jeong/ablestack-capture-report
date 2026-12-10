"""Write an editable Word report using the bundled Office Open XML template."""
from copy import deepcopy
from itertools import count
from pathlib import Path
from posixpath import normpath
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

from report import A, R, REL, TERMINAL_TOPICS, png_dimensions, screen_notes, xml

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
WP = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"
DOCUMENT = "word/document.xml"
DOCUMENT_RELS = "word/_rels/document.xml.rels"
MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
DEVICE_LABELS = {"cockpit": "Cube", "glue": "Glue", "mold": "Mold", "wall": "Wall"}


def text_run(paragraph, text):
    element = ET.SubElement(ET.SubElement(paragraph, W + "r"), W + "t")
    element.set(XML_SPACE, "preserve")
    element.text = text


def paragraph(body, text="", style="", keep_next=False):
    node = ET.SubElement(body, W + "p")
    if style or keep_next:
        properties = ET.SubElement(node, W + "pPr")
        if style:
            ET.SubElement(properties, W + "pStyle", {W + "val": style})
        if keep_next:
            ET.SubElement(properties, W + "keepNext")
    if text:
        text_run(node, text)
    return node


def add_inventory(body, table, devices, mode):
    prototype = table.findall(W + "tr")[1]
    table.remove(prototype)
    merge_hosts = sum(kind == "cockpit" for kind, _, _, _ in devices) > 1
    first_host = True
    for kind, name, host, screens in devices:
        if kind == "glue" and mode != "HCI":
            continue
        row = deepcopy(prototype)
        cells = row.findall(W + "tc")
        label = DEVICE_LABELS[kind]
        if kind == "cockpit" and merge_hosts:
            merge = "restart" if first_host else "continue"
            properties = cells[0].find(W + "tcPr")
            # The merge element precedes cell alignment in the Word schema.
            properties.insert(1, ET.Element(W + "vMerge", {W + "val": merge}))
            if not first_host:
                label = ""
            first_host = False
        for cell, value in zip(cells, (label, name, host, ", ".join(screens) or "첨부된 화면 없음")):
            if value:
                text_run(cell.find(W + "p"), value)
        table.append(row)
    body.append(table)


def add_capture(body, prototype, links, package, png_path, title, index, figure):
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
    caption = paragraph(body, style="Caption")
    text_run(caption, "<그림 ")
    sequence = ET.SubElement(caption, W + "fldSimple", {W + "instr": " SEQ Figure \\* ARABIC "})
    text_run(sequence, str(figure))
    text_run(caption, f"> {title}")


def write_word_report(folder, project, operator, mode, rows, stamp, devices, evidence=()):
    path = folder / "report.docx"
    template = Path(__file__).with_name("layout.docx")
    temp = path.with_suffix(".docx.part")
    try:
        with ZipFile(template) as source, ZipFile(temp, "w", ZIP_DEFLATED) as package:
            document = ET.fromstring(source.read(DOCUMENT))
            document.attrib.pop(MC + "Ignorable", None)
            body = document.find(W + "body")
            image = body.find(W + "p")
            inventory, cover = body.findall(W + "tbl")
            section = body.find(W + "sectPr")
            body.remove(image)
            body.remove(inventory)
            body.remove(cover)
            body.remove(section)
            links = ET.fromstring(source.read(DOCUMENT_RELS))
            prototype_id = image.find(".//" + "{" + A + "}blip").get("{" + R + "}embed")
            prototype_link = next(link for link in links if link.get("Id") == prototype_id)
            prototype_media = normpath("word/" + prototype_link.get("Target"))
            links.remove(prototype_link)
            for name in source.namelist():
                if name not in {DOCUMENT, DOCUMENT_RELS, prototype_media}:
                    package.writestr(name, source.read(name))

            paragraph(body, f"{project} 구축 완료 보고서", "Title")
            for row, value in zip(cover.findall(W + "tr"), (operator or "미기재", mode, stamp)):
                text_run(row.findall(W + "tc")[1].find(W + "p"), value)
            body.append(cover)
            # Keep the floating cover table anchored before the body page break.
            paragraph(body, style="CoverAnchor")
            paragraph(body, "ABLESTACK 구성 정보 및 기능 테스트", "ReportBodyTitle")
            captured = sum(row["status"] == "success" for row in rows)
            paragraph(body, f"{mode} 환경의 관리 화면과 터미널 조회 기록을 정리했습니다. "
                            f"화면 기록 {len(rows)}건 중 {captured}건에 원본 캡처를 첨부했습니다.")
            paragraph(body, "구축 구성 및 캡처 항목", "Heading2")
            add_inventory(body, inventory, devices, mode)

            figures = count(1)
            if rows:
                paragraph(body, "화면별 증빙", "Heading1")
            for index, row in enumerate(rows, 1):
                name = row["name"].replace(" · ", " ")
                success = row["status"] == "success"
                _, purpose, detail = screen_notes(row.get("kind"), row.get("screen"))
                paragraph(body, name, "Heading2")
                paragraph(body, f"{purpose} 확인 항목은 {detail}입니다.", keep_next=True)
                if row.get("kind") == "cockpit" and row.get("screen") in TERMINAL_TOPICS:
                    paragraph(body, "터미널에서는 uname -r로 커널 버전을 조회하고, aspkg로 "
                                    "CloudStack과 CA 인증서 패키지의 설치 내역을 조회합니다.", keep_next=True)
                if success:
                    add_capture(body, image, links, package, folder / row["png"], name, index, next(figures))
                else:
                    paragraph(body, f"캡처에 실패했습니다. {row['reason']}")

            if evidence:
                paragraph(body, "현장 제출 증빙", "Heading1")
                for index, item in enumerate(evidence, len(rows) + 1):
                    paragraph(body, item["name"], "Heading2")
                    paragraph(body, item["category"], "ReportMetadata", keep_next=True)
                    if item["note"]:
                        paragraph(body, item["note"], keep_next=True)
                    add_capture(body, image, links, package, folder / item["png"], item["name"], index, next(figures))

            body.append(section)
            package.writestr(DOCUMENT, xml(document))
            package.writestr(DOCUMENT_RELS, xml(links))
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)
    return path
