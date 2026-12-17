"""Create one landscape A4 Word file using standard, individually editable inline pictures."""

import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from xml.sax.saxutils import quoteattr
from xml.etree import ElementTree as ET
from zipfile import ZipFile, ZIP_DEFLATED

from proofs import signature, pdf

WORD = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
DRAW = "http://schemas.openxmlformats.org/drawingml/2006"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG = "http://schemas.openxmlformats.org/package/2006/relationships"
CONTENT = """<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Default Extension="jpg" ContentType="image/jpeg"/>
<Default Extension="png" ContentType="image/png"/>
<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
</Types>"""


def render_picture(key, label, w, h):
    width, height = int(w * 12700), int(h * 12700)
    name = quoteattr(label)
    return f"""<w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0">
    <wp:extent cx="{width}" cy="{height}"/>
    <wp:docPr id="{key}" name={name} descr={name}/>
    <wp:cNvGraphicFramePr><a:graphicFrameLocks noChangeAspect="1"/></wp:cNvGraphicFramePr>
    <a:graphic><a:graphicData uri="{DRAW}/picture"><pic:pic>
    <pic:nvPicPr><pic:cNvPr id="{key}" name={name}/><pic:cNvPicPr/></pic:nvPicPr>
    <pic:blipFill><a:blip r:embed="rId{key}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>
    <pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{width}" cy="{height}"/></a:xfrm>
    <a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr>
    </pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r>"""


def image_bytes(shot):
    if signature(shot.path) != shot.stamp:
        raise ValueError(f"{shot.path.name} 已变化，请重新导入。")
    data = shot.path.read_bytes()
    with pdf.open(stream=data, filetype=shot.path.suffix.lstrip(".")) as doc:
        page = doc[0]
        info = page.get_image_info()[0]
        a, b, c, d, _, _ = info["transform"]
        if b == c == 0 and a > 0 and d > 0 and info["colorspace"] in (1, 3):
            if data.startswith(b"\x89PNG"):
                return "png", data, info["width"] / info["height"]
            if data.startswith(b"\xff\xd8"):
                return "jpg", data, info["width"] / info["height"]
        factor = min(4200, max(info["width"], info["height"])) / max(
            page.rect.width, page.rect.height
        )
        pix = page.get_pixmap(matrix=pdf.Matrix(factor, factor), alpha=False)
        return "png", pix.tobytes("png"), pix.width / pix.height


# 297 x 210 mm, 12.7 mm margins. Leave room for baseline descent and paragraph spacing.
MAX_WIDTH = 758
MAX_HEIGHT = 508
GAP = 6


def arrange(images):
    row = []
    ratio = 0
    for image in images:
        candidate = ratio + image[1]
        if row and (len(row) >= 3 or (MAX_WIDTH - GAP * len(row)) / candidate < MAX_HEIGHT * 0.86):
            yield row
            row = []
            ratio = 0
        row.append(image)
        ratio += image[1]
    if row:
        yield row


def write_docx(grouped, destination):
    if not grouped:
        raise ValueError("请先关联至少一张截图。")
    path = Path(destination).resolve()
    if path.suffix.lower() != ".docx":
        raise ValueError("请使用 .docx 扩展名。")
    if path.exists():
        raise FileExistsError("已存在同名文件，请另选文件名。")
    with NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False) as temp:
        target = Path(temp.name)
    try:
        pages = count = 0
        relations = []
        paragraphs = []
        with ZipFile(target, "w", compression=ZIP_DEFLATED, compresslevel=2) as out:
            out.writestr("[Content_Types].xml", CONTENT)
            out.writestr(
                "_rels/.rels",
                f'<Relationships xmlns="{PKG}"><Relationship Id="rId1" Type="{REL}/officeDocument" Target="word/document.xml"/></Relationships>',
            )
            for title, shots in grouped:
                pictures = []
                for shot in shots:
                    ext, data, ratio = image_bytes(shot)
                    count += 1
                    media = f"media/pic{count}.{ext}"
                    out.writestr("word/" + media, data)
                    relations.append(
                        f'<Relationship Id="rId{count}" Type="{REL}/image" Target="{media}"/>'
                    )
                    pictures.append((count, ratio, title + " · " + shot.kind))
                for row in arrange(pictures):
                    height = min(
                        MAX_HEIGHT, (MAX_WIDTH - GAP * (len(row) - 1)) / sum(pic[1] for pic in row)
                    )
                    br = "<w:pageBreakBefore/>" if pages else ""
                    pages += 1
                    drawings = [
                        render_picture(idx, label, height * ratio, height)
                        for idx, ratio, label in row
                    ]
                    space = '<w:r><w:rPr><w:sz w:val="16"/></w:rPr><w:t xml:space="preserve">  </w:t></w:r>'
                    paragraphs.append(
                        f'<w:p><w:pPr>{br}<w:widowControl w:val="0"/><w:snapToGrid w:val="0"/><w:spacing w:before="0" w:after="0" w:line="240" w:lineRule="auto"/><w:jc w:val="left"/><w:rPr><w:sz w:val="4"/></w:rPr></w:pPr>{space.join(drawings)}</w:p>'
                    )
            if not count:
                raise ValueError("没有可导出的截图。")
            out.writestr(
                "word/_rels/document.xml.rels",
                f'<Relationships xmlns="{PKG}">{"".join(relations)}</Relationships>',
            )
            out.writestr(
                "word/document.xml",
                f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
            <w:document xmlns:w="{WORD}" xmlns:r="{REL}" xmlns:a="{DRAW}/main" xmlns:wp="{DRAW}/wordprocessingDrawing" xmlns:pic="{DRAW}/picture">
            <w:body>{"".join(paragraphs)}<w:sectPr>
            <w:pgSz w:w="16838" w:h="11906" w:orient="landscape"/>
            <w:pgMar w:top="720" w:right="720" w:bottom="720" w:left="720" w:header="0" w:footer="0" w:gutter="0"/>
            </w:sectPr></w:body></w:document>""",
            )
        with ZipFile(target) as z:
            xml = ET.fromstring(z.read("word/document.xml"))
            if z.testzip() or len(xml.findall(".//{" + WORD + "}drawing")) != count:
                raise ValueError("Word 图片校验失败。")
        os.rename(target, path)
        return count, pages
    finally:
        target.unlink(missing_ok=True)
