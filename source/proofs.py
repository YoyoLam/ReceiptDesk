"""Local evidence matching. Only uniquely supported assignments enter the proposed export."""

import re
import hashlib
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from receipts import compact, pdf, ocr, allocate

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff"}
AMOUNT = re.compile(r"(-?\d+(?:\.\d{1,2})?)元")
ORDER = re.compile(
    r"(?:订单(?:编?号|号码|ID|号吗)?|商户单号|交易单号|发票号码|预订号|订单编码)[:：,，.·#-]?(\d{8,32})(?!\d)",
    re.I,
)
PRICE = r"(\d{1,7}(?:\.\d{1,2})?)(?![\d.])"


def images_in(paths):
    files = {}
    for arg in paths:
        path = Path(arg).resolve(strict=True)
        choices = sorted(path.rglob("*")) if path.is_dir() else [path]
        for p in choices:
            if p.suffix.lower() in IMAGE_EXTENSIONS and p.is_file() and not p.is_symlink():
                files[p] = None
    return list(files)


def invoice_items(items):
    return [
        i
        for i in items
        if i.enabled
        and not i.locked
        and not i.form
        and not i.ride
        and not i.proposal.startswith("行程单")
        and "报销单" not in i.proposal
    ]


@dataclass
class Bill:
    item: object
    title: str
    amount: Decimal | None
    ids: set
    shops: set
    day: str
    kind: str
    folders: set


@dataclass
class Proof:
    path: Path
    stamp: tuple
    kind: str = ""
    amounts: set = field(default_factory=set)
    ids: set = field(default_factory=set)
    assigned: int | None = None
    hint: int | None = None
    reason: str = ""
    ignored: bool = False
    broken: bool = False
    text: str = ""
    raw: str = ""
    manual: bool = False


def signature(path):
    stat = path.stat()
    return (stat.st_size, stat.st_mtime_ns)


def bills_for(items):
    targets = allocate(items)
    bills = []
    seen = {}
    for item in invoice_items(items):
        item.check()
        with item.path.open("rb") as f:
            digest = hashlib.file_digest(f, "sha256").digest()
        if digest in seen:
            seen[digest].folders.add(item.path.parent)
            continue
        raw = item.evidence_text
        if not raw:
            with pdf.open(item.path) as doc:
                raw = doc[0].get_text(sort=True)
        t = compact(raw)
        ids = set(ORDER.findall(t))
        ids.update(re.findall(r"(?<!\d)\d{12,24}(?!\d)", item.path.stem))
        if item.code:
            ids.add(item.code)
        shops = set()
        for line in raw.splitlines():
            parties = re.findall(r"名称[:：]\s*([^\s]{4,50})", line)
            if len(parties) > 1:
                shops.add(parties[-1])
        match = AMOUNT.search(item.proposal)
        amount = Decimal(match[1]) if match else None
        kind = item.proposal[: match.start()] if match else ""
        date = re.search(r"开票日期:?(\d{4})年(\d\d?)月(\d\d?)日", t)
        day = "".join(v.zfill(2) for v in date.groups()) if date else ""
        bill = Bill(
            item, targets[item.path].stem, amount, ids, shops, day, kind, {item.path.parent}
        )
        bills.append(bill)
        seen[digest] = bill
    return bills


def extract_prices(raw):
    # OCR often returns a middle dot or comma instead of a decimal point.
    amounts = set()
    for row in raw.splitlines():
        line = compact(row).replace("￥", "¥").replace("·", ".")
        line = re.sub(r"(?<=座¥)(\d+?)\d{2}车厢", r"\1车厢", line)
        line = re.sub(r"(?<=\d),(?=\d{3}(?:[.,]\d{2})?(?!\d))", "", line)
        line = re.sub(r"(?<=\d),(?=\d{2}(?!\d))", ".", line)
        if re.search(
            "优惠券|共优惠|已优惠|立减|商品原价|优惠抵|折扣|已节省", line
        ) and not re.search("实付|合计", line):
            continue
        for exp in [
            r"(?:实付(?:金额|款|价)?|应付金额|支付金额|付款金额|下单金额|订单金额|总金额|总价|合计|共计|支付合计|实际支付|消费金额)[:¥-]*"
            + PRICE,
            r"¥" + PRICE,
            r"^[-一—.−+]" + PRICE + r"(?:元|人民币)?$",
            r"^(\d{1,7}\.\d{1,2})$",
            r"(?<![\d.])" + PRICE + r"元(?:$|[,。])",
        ]:
            for value in re.findall(exp, line):
                if Decimal(value) > 0:
                    amounts.add(Decimal(value))
    return amounts


def evidence_type(path, raw):
    name = path.stem
    if re.search("支付|付款|交易记录|扣款", name):
        return "支付"
    if re.search("订单|订票|价格明细", name):
        return "订单"
    if "订单详情" in raw[:35]:
        return "订单"
    if re.search(
        "账单详情|支付成功|交易详情|支出金额|付款成功|支付时间|当前状态支付|Paymentsuccessful",
        raw,
        re.I,
    ):
        return "支付"
    if re.search("订单详情|订单号|订单编号|下单|已完成|交易成功|实付款|费用明细|订单金额", raw):
        return "订单"
    if re.search("支付|付款|交易记录|扣款", path.parent.name) and "订单" not in path.parent.name:
        return "支付"
    if "订单" in path.parent.name and not re.search("支付|付款", path.parent.name):
        return "订单"
    return "其他"


def read_proof(path, cached=None):
    mark = signature(path)
    shot = Proof(path, mark)
    try:
        with pdf.open(path) as doc:
            if len(doc) != 1:
                raise ValueError("请将多页图片分别另存")
            if cached is None:
                try:
                    cached = ocr(doc[0])
                except Exception:
                    cached = ""
                    shot.reason = "未读取到文字，请手动关联"
            if doc[0].rect.is_empty:
                raise ValueError("图片无内容")
    except Exception:
        shot.broken = True
        shot.reason = "图片无法打开，请检查格式"
        return shot
    shot.raw = cached
    shot.text = compact(cached)
    shot.kind = evidence_type(path, shot.text)
    shot.amounts = extract_prices(cached)
    shot.ids = {v for v in ORDER.findall(shot.text) if len(v) >= 10}
    shot.ids.update(re.findall(r"(?<!\d)\d{12,24}(?!\d)", path.stem))
    if re.search(r"比价|参考价|商品参考价格", path.stem + shot.text):
        shot.kind = "其他"
        shot.reason = "比价资料，请确认是否纳入"
    return shot


def link(shot, bills):
    if shot.broken or shot.reason.startswith("比价"):
        return
    by_number = [i for i, b in enumerate(bills) if b.ids & shot.ids]
    by_price = [i for i, b in enumerate(bills) if b.amount in shot.amounts]
    if len(by_number) == 1:
        i = by_number[0]
        if shot.amounts and bills[i].amount is not None and i not in by_price:
            shot.hint = i
            shot.reason = "单号相符，金额需核对"
        else:
            shot.assigned = i
            shot.reason = "单号一致"
        return
    if len(by_number) > 1:
        by_price = [i for i in by_price if i in by_number]
        if not by_price:
            shot.reason = "同一订单有多张发票"
            return
    local = [i for i, b in enumerate(bills) if shot.path.parent in b.folders]
    if len(by_price) > 1:
        if len(local) == 1 and local[0] in by_price:
            shot.hint = local[0]
        matched = [i for i in by_price if any(v in shot.text for v in bills[i].shops)]
        if len(matched) == 1:
            shot.hint = matched[0]
        elif not matched:
            dates = re.findall(r"(20\d{2})[年./一-](\d{1,2})[月./一-](\d{1,2})", shot.text)
            days = {"".join(s.zfill(2) for s in day) for day in dates}
            dated = [i for i in by_price if bills[i].day in days]
            if len(dated) == 1:
                shot.hint = dated[0]
        shot.reason = "有多张发票符合金额，需核对"
        return
    by_name = []
    for i, b in enumerate(bills):
        amount_name = b.amount is not None and any(
            Decimal(x) == b.amount
            for x in re.findall(r"(?<![\d.])(\d{1,7}(?:\.\d{1,2})?)(?![\d.])", shot.path.stem)
        )
        keyword = (
            len(b.kind) >= 2
            and b.kind in shot.path.stem
            and not (b.kind == "鼠标" and "鼠标垫" in shot.path.stem)
        )
        if amount_name or keyword or any(v in shot.text for v in b.shops):
            by_name.append(i)
    if len(by_price) == 1:
        i = by_price[0]
        if shot.kind == "其他":
            shot.hint = i
            shot.reason = "金额相同，请确认图片用途"
            return
        if (local and i not in local) or (len(by_name) == 1 and by_name[0] != i):
            shot.hint = i
            shot.reason = "金额与文件线索冲突"
            return
        shot.assigned = i
        shot.reason = f"金额一致  ¥{bills[i].amount:.2f}"
        return
    if len(by_name) == 1:
        shot.hint = by_name[0]
        shot.reason = "文件名或商户相符，请确认"
    elif len(local) == 1 and shot.kind in ("订单", "支付"):
        shot.hint = local[0]
        shot.reason = "同目录候选，请核对金额"
    elif not shot.reason:
        shot.reason = "没有唯一匹配"


def match_proofs(bills, paths, progress=None, cache=None, stop=None, links=None):
    shots = []
    for n, path in enumerate(paths, 1):
        if stop and stop.is_set():
            raise InterruptedError("已停止识别")
        if progress:
            progress(n, len(paths))
        key = (path, signature(path))
        shot = read_proof(path, cache.get(key) if cache is not None else None)
        if cache is not None and shot.text:
            cache[key] = shot.raw
        shot.raw = ""
        previous = links.get(key) if links else None
        if previous and not shot.broken:
            item, kind, ignored = previous
            index = next((k for k, b in enumerate(bills) if b.item is item), None)
            shot.kind = kind
            shot.ignored = ignored
            shot.assigned = index
            shot.manual = True
            shot.reason = (
                "已忽略"
                if ignored
                else ("手动指定" if index is not None else "之前关联的发票未勾选，请核对")
            )
        else:
            link(shot, bills)
        shots.append(shot)
    # A second order-detail screenshot can carry the same order ID but no price.
    seen = defaultdict(set)
    for shot in shots:
        if shot.assigned is not None:
            for number in shot.ids:
                seen[number].add(shot.assigned)
    for shot in shots:
        if shot.manual:
            shot.text = ""
            continue
        matches = set().union(*(seen[number] for number in shot.ids))
        if len(matches) > 1 and shot.assigned is not None:
            shot.hint, shot.assigned = shot.assigned, None
            shot.reason = "同一单号有多个候选"
        if (
            len(matches) == 1
            and shot.assigned is None
            and shot.reason
            in ("同目录候选，请核对金额", "没有唯一匹配", "文件名或商户相符，请确认")
        ):
            i = next(iter(matches))
            if (shot.hint is None or shot.hint == i) and (
                not shot.amounts or bills[i].amount in shot.amounts
            ):
                shot.assigned = i
                shot.reason = "与已匹配截图的订单号一致"
        shot.text = ""
    for i, bill in enumerate(bills):
        payments = [s for s in shots if s.hint == i and s.kind == "支付" and s.assigned is None]
        if len(payments) < 2 or not bill.amount:
            continue
        amounts = [{v for v in s.amounts if 0 < v < bill.amount} for s in payments]
        if all(len(a) == 1 for a in amounts) and sum(next(iter(a)) for a in amounts) == bill.amount:
            for shot in payments:
                shot.reason = f"{len(payments)} 笔支付合计相符，需确认"
    return shots


def groups(bills, shots):
    result = []
    for index, bill in enumerate(bills):
        members = [p for p in shots if p.assigned == index and not p.ignored and not p.broken]
        members.sort(key=lambda p: ({"订单": 0, "支付": 1}.get(p.kind, 2), p.path.name))
        if members:
            bill.item.check()
            result.append((bill.title, members))
    return result
