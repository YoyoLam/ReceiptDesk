import os
import re
import subprocess
import tempfile
import unicodedata
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from collections import Counter

import pymupdf as pdf
from invoice_rules import extra_kind, ride_name

pdf.TOOLS.mupdf_display_errors(False)
pdf.TOOLS.mupdf_display_warnings(False)
OCR_SCRIPT = Path(__file__).with_name("ocr.ps1").read_text(encoding="utf-8")
OUTPUT_TAG = "ReceiptDesk / merged"
FORM = re.compile(r"^\d{4}-\d\d-\d\d .+差旅 \d{8,24}$")
KNOWN = re.compile(
    r"^(?:机票(?:及退票费|附加服务)?|酒店|高铁票|动车票|火车票|打车(?:通行费)?|通行费|餐饮|航空保险|保险|高铁改签费|改签费|退票费|会议费|停车费|加油费|市内交通|办公用品|打印费|培训费|汽车票|船票)-?\d+\.\d{2}元(?:（[^）]+）)*$"
)
EXCLUDE = re.compile(
    r"会议通知|入住证明|酒店水单|支付记录|订单详情|付款记录|订单截图|运单明细|法人证书"
)
MONEY = r"([+-]?\d[\d,]*\.\d{2})"
LAYOUTS = {
    "original": "原始尺寸与方向",
    "auto": "A4 随原页横竖",
    "portrait": "A4 纵向",
    "landscape": "A4 横向",
}


@dataclass
class Item:
    path: Path
    size: int
    mtime: int
    pages: int = 0
    proposal: str = ""
    code: str = ""
    status: str = "待确认"
    enabled: bool = False
    form: bool = False
    locked: bool = False
    note: str = ""
    evidence_text: str = ""
    ride: bool = False

    def check(self):
        current = self.path.stat()
        if (current.st_size, current.st_mtime_ns) != (self.size, self.mtime):
            raise ValueError(f"{self.path.name} 已变化，请重新导入。")


def compact(s):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", s))


def ocr(page):
    with tempfile.TemporaryDirectory(prefix="receipt-") as folder:
        image = Path(folder) / "page.png"
        scale = 2100 / max(page.rect.width, page.rect.height)
        page.get_pixmap(matrix=pdf.Matrix(scale, scale), alpha=False).save(str(image))
        powershell = (
            Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        )
        result = subprocess.run(
            [str(powershell), "-NoProfile", "-NonInteractive", "-Command", OCR_SCRIPT],
            capture_output=True,
            timeout=35,
            creationflags=subprocess.CREATE_NO_WINDOW,
            env=dict(os.environ, RECEIPT_IMAGE=str(image)),
        )
        if result.returncode:
            raise ValueError("Windows 中文识别不可用")
    boxes = []
    for line in result.stdout.decode("utf-8-sig").splitlines():
        parts = line.split("|", 3)
        if len(parts) == 4 and all(v.isdecimal() for v in parts[:3]):
            x, y, height = map(int, parts[:3])
            boxes.append((y + height / 2, x, height, compact(parts[3])))
    rows = []
    for y, x, height, value in sorted(boxes):
        if not rows or y - rows[-1][0] > max(height * 0.6, 6):
            rows.append((y, []))
        rows[-1][1].append((x, value))
    return "\n".join(" ".join(v for x, v in sorted(row)) for _, row in rows)


def form_name(raw):
    text = compact(raw)
    number = re.search(r"(?:预约单号|报销单号)[:.]*([0-9]{8,24})(?!\d)", text)
    start = re.search(
        r"(?:自|出差起始日[期]?[:]?|起始日期:?)((?:19|20)\d\d)[年./-](\d{1,2})[月./-](\d{1,2})日?",
        text,
    )
    if not number or not start:
        return ""
    try:
        day = date(*map(int, start.groups()))
    except ValueError:
        return ""
    city = ""
    for line in raw.splitlines():
        match = re.search(
            r"出差地点[:：]?\s*([\u4e00-\u9fff·]{2,14}?)(?=\s|共\d|自20|至20|出差|日期|$)",
            unicodedata.normalize("NFKC", line),
        )
        if match:
            city = match[1]
            break
    if not city:
        m = re.search(r"出差地点:?([\u4e00-\u9fff·]{2,12}?)(?=共\d|自20|至20|出差人数|日期)", text)
        if m:
            city = m[1]
    if not city or re.search("出差|人数|姓名|日期|事由|天数|申请|共$", city):
        return ""
    return f"{day.isoformat()} {city}差旅 {number[1]}"


def invoice_name(text, source):
    if "发票" not in text and "电子客票" not in text and "行程单" not in text:
        return ""
    rail = "铁路电子客票" in text or "电子客票号" in text or "铁路客票" in text
    if rail:
        match = re.search(r"(票价|改签费|退票费):?¥?" + MONEY, text)
        if not match:
            return ""
        amount = match[2]
        if match[1] == "改签费":
            kind = "高铁改签费" if re.search(r"G\d{1,5}", text) else "改签费"
        elif match[1] == "退票费":
            kind = "退票费"
        elif re.search(r"站[GC]\d{1,5}", text):
            kind = "高铁票"
        elif re.search(r"站D\d{1,5}", text):
            kind = "动车票"
        else:
            kind = "火车票"
    else:
        match = re.search(r"小写\)?:?¥?" + MONEY, text)
        if not match and "航空运输电子客票行程单" in text:
            match = re.search(r"(?:合计|总计)(?:TOTAL)?[:¥]*(?:CNY)?" + MONEY, text)
        if not match:
            return ""
        amount = match[1]
        rules = [
            (r"通行费", "打车通行费" if re.search("用车|打车|网约车|出租车", source) else "通行费"),
            (r"住宿费|代订住宿|住宿服务|宾馆住宿|客房费|房费", "酒店"),
            (r"航空意外|航空铁路|航意险|航延险|航班延误险", "航空保险"),
            (r"财产保险|人身保险|意外险|保险费", "保险"),
            (r"代订附加产品|代订附加服务", "机票附加服务"),
            (r"机票费|代订机票|航空运输电子客票行程单|航空运输服务", "机票"),
            (r"客运服务|出租汽车|出租车|网约车|网络预约出租", "打车"),
            (r"餐饮服务|餐费|餐饮费", "餐饮"),
            (r"停车费|停车服务", "停车费"),
            (r"会务费|会议费|会议服务", "会议费"),
            (r"培训费|培训服务", "培训费"),
            (r"汽油|柴油", "加油费"),
            (r"办公用品|文具用品", "办公用品"),
            (r"打印费|复印费|图文快印", "打印费"),
        ]
        kind = next((k for pattern, k in rules if re.search(pattern, text)), "")
        if kind == "机票" and (
            "退改费" in text or "退票费" in text or re.search(r"机票费\*退", text)
        ):
            kind = "机票及退票费"
        if not kind:
            kind = extra_kind(text, source)
            if not kind:
                return ""
    return f"{kind}{Decimal(amount.replace(',', '')):.2f}元"


def inspect(path):
    stat = path.stat()
    item = Item(path, stat.st_size, stat.st_mtime_ns)
    try:
        with pdf.open(path) as doc:
            if doc.needs_pass or not doc.is_pdf or not doc.page_count:
                raise ValueError("文件加密或无可读页面")
            item.pages = doc.page_count
            if doc.metadata.get("producer") == OUTPUT_TAG:
                return None
            item.form = bool(FORM.fullmatch(path.stem))
            item.ride = bool(re.fullmatch(r"行程单\d+\.\d{2}元(?:（[^）]+）)*", path.stem))
            if item.form or KNOWN.fullmatch(path.stem) or item.ride:
                item.status, item.proposal, item.enabled = "已命名", path.stem, True
                return item
            if EXCLUDE.search(path.stem) and "发票" not in path.stem:
                item.status = "其他附件"
                return item
            page = doc[0]
            raw = page.get_text(sort=True)
            scanned = len(compact(raw)) < 45
            if scanned:
                try:
                    raw = ocr(page)
                except Exception as exc:
                    item.note = str(exc)
                    item.status = "需手填"
                    return item
            t = compact(raw)
            item.evidence_text = raw
            item.form = "差旅费报销单" in t or ("出差地点" in t and "预约单号" in t)
            code = re.search(r"发票号码:?([0-9]{8,20})", t)
            item.code = code[1] if code else ""
            ride = ride_name(t)
            if item.form:
                item.proposal = form_name(raw)
            elif ride:
                item.proposal = ride
                item.ride = True
            elif item.pages == 1:
                item.proposal = invoice_name(t, path.stem)
            else:
                item.note = "多页文件，请核实内容后填写名称。"
            if item.proposal:
                if re.fullmatch(re.escape(item.proposal) + r"(?:（[^）]+）)*", path.stem):
                    item.proposal = path.stem
                    item.status = "已命名"
                else:
                    item.status = "扫描识别" if scanned else "已识别"
                item.enabled = True
            elif scanned:
                item.status = "需手填"
            return item
    except Exception as exc:
        item.status, item.locked, item.note = "读取失败", True, str(exc)
        return item


def collect(inputs):
    paths = {}
    for arg in inputs:
        p = Path(arg).expanduser().resolve(strict=True)
        if p.is_dir():
            files = sorted(p.rglob("*.pdf"))
        elif p.suffix.lower() == ".pdf":
            files = [p]
        else:
            raise ValueError("请选择 PDF 文件或文件夹。")
        for f in files:
            if f.is_file() and not f.is_symlink() and not f.name.startswith(".receipt-"):
                paths.setdefault(f, None)
    return list(paths)


def valid_stem(name):
    if (
        not name.strip()
        or len(name) > 180
        or name.endswith((".", " "))
        or re.search(r'[<>:"/\\|?*\x00-\x1f]', name)
        or re.fullmatch(r"(?i)(?:con|prn|aux|nul|com\d|lpt\d)(?:\..*)?", name)
    ):
        raise ValueError("文件名为空、过长或含 Windows 不允许的字符。")
    return name


def allocate(items):
    active = [i for i in items if i.enabled and not i.locked]
    counts = Counter(i.path.with_name(valid_stem(i.proposal) + ".pdf") for i in active)
    targets = {}
    used = set()
    for item in active:
        dest = item.path.with_name(item.proposal + ".pdf")
        if dest != item.path and (dest.exists() or dest in used or counts[dest] > 1):
            suffix = f"（发票尾号{item.code[-4:]}）" if item.code else ""
            base = item.proposal + suffix
            dest = item.path.with_name(base + ".pdf")
            index = 2
            while dest in used or (dest != item.path and dest.exists()):
                dest = item.path.with_name(f"{base}（{index}）.pdf")
                index += 1
        used.add(dest)
        targets[item.path] = dest
    return targets


def rename(items):
    targets = allocate(items)
    changes = [
        (i, targets[i.path]) for i in items if i.path in targets and targets[i.path] != i.path
    ]
    undo = []
    try:
        for item, target in changes:
            item.check()
            if target.exists():
                raise FileExistsError(target)
            item.path.rename(target)
            undo.append((target, item.path))
    except Exception as exc:
        errors = []
        for new, old in reversed(undo):
            try:
                new.rename(old)
            except OSError:
                errors.append(str(new))
        if errors:
            raise RuntimeError("有文件无法回滚，请重新导入核对：" + "、".join(errors)) from exc
        raise
    for item, target in changes:
        item.path = target
        item.proposal = target.stem
        item.status = "已命名"
    return len(changes)


def merge(items, destination, layout="original", first=False):
    selected = [i for i in items if i.enabled and not i.locked]
    if not selected:
        raise ValueError("请先勾选要合并的文件。")
    output = Path(destination).resolve()
    if output.suffix.lower() != ".pdf":
        raise ValueError("输出文件名应以 .pdf 结尾。")
    if output.exists():
        raise FileExistsError("已存在同名文件，请另选文件名。")
    toc, sizes = [], []
    with tempfile.NamedTemporaryFile(
        dir=output.parent, prefix=".receipt-", suffix=".tmp", delete=False
    ) as fp:
        temp = Path(fp.name)
    try:
        with pdf.open() as result:
            for item in selected:
                item.check()
                with pdf.open(item.path) as doc:
                    if doc.needs_pass or len(doc) != item.pages:
                        raise ValueError(f"请重新导入 {item.path.name}")
                    count = 1 if first else len(doc)
                    toc.append([1, item.path.stem, len(result) + 1])
                    if layout == "original":
                        sizes.extend((doc[k].rect.width, doc[k].rect.height) for k in range(count))
                        result.insert_pdf(doc, from_page=0, to_page=count - 1)
                    else:
                        for k in range(count):
                            page = doc[k]
                            if page.rotation:
                                page.remove_rotation()
                            wide = layout == "landscape" or (
                                layout == "auto" and page.rect.width > page.rect.height
                            )
                            w, h = (842, 595) if wide else (595, 842)
                            sizes.append((w, h))
                            if page.first_annot or page.first_widget:
                                doc.bake()
                            target = result.new_page(width=w, height=h)
                            if doc[k].get_contents():
                                target.show_pdf_page(target.rect, doc, k, keep_proportion=True)
            result.set_toc(toc)
            result.set_metadata({"producer": OUTPUT_TAG, "title": output.stem})
            result.save(temp, garbage=3, deflate=True)
        with pdf.open(temp) as check:
            if len(check) != len(sizes) or len(check.get_toc()) != len(toc):
                raise ValueError("合并页数或书签校验失败。")
            for page, (w, h) in zip(check, sizes):
                if abs(w - page.rect.width) > 0.1 or abs(h - page.rect.height) > 0.1:
                    raise ValueError("页面尺寸校验失败。")
        temp.rename(output)
    finally:
        temp.unlink(missing_ok=True)
    return len(sizes)
