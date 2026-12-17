"""Invoice item and ride-statement fields, independent of the display language of filenames."""

import re
from decimal import Decimal


# The text layer of some statements draws every amount twice in the same position.
def ride_name(text):
    if "航空运输" in text or "航空电子客票" in text:
        return ""
    if not re.search(r"行程单|行程报销单|TRIPTABLE|行程总计|网约车行程", text, re.I):
        return ""
    summary = re.split(r"序号|上车时间|出发时间|订单总金额", text, maxsplit=1)[0]
    pattern = r"(?:合计金额|总金额|合计|总计|总费用|共计|可开票金额|费用合计)(?:人民币)?[:¥ ]*([0-9][0-9,]*\.\d{2})(?:\1)?(?:元|人民币|$|[^\d.])"
    amounts = {Decimal(s.replace(",", "")) for s in re.findall(pattern, summary)}
    if not amounts:
        amounts = {
            Decimal(s)
            for s in re.findall(r"(?:合计|共计|总费用|总金额)[:¥]*([0-9]+(?:\.\d)?)元", summary)
        }
    if len(amounts) == 1:
        return f"行程单{amounts.pop():.2f}元"
    return ""


def extra_kind(text, source):
    # Restrict content rules to billed items, not buyer, seller or remittance notes.
    rows = text.partition("价税合计")[0]
    stars = re.findall(r"\*([^*\d]{2,14})\*", rows)
    details = rows[rows.find("*") :] if stars else rows
    rules = [
        ("收派服务|快递服务|快递费|邮寄费|邮政服务", "快递"),
        ("装订本|装订费|印刷服务|印刷费|打印装订|图文制作", "打印装订"),
        ("技术服务|技术咨询|技术开发|软件开发服务", "技术服务"),
        ("检验检测|实验测试|检测费|测试费|化验费|测试化验", "测试化验"),
        ("加工费|加工服务", "加工费"),
        ("版面费|论文发表", "版面费"),
        ("出版服务|出版费", "出版费"),
        ("数据库服务|数据库使用", "数据库"),
        ("软件服务|软件使用|软件订阅|信息技术服务|软件许可", "软件服务"),
        ("云服务|云计算|云服务器", "云服务"),
        ("话费|移动通信|电信服务|通讯费", "通信费"),
        ("文献检索|查新费", "文献检索"),
        ("注册费|会务服务", "会议费"),
        ("餐饮|工作餐|餐食", "餐饮"),
        ("办公家具|人体工学椅|电脑椅|办公椅|电竞椅", "办公椅"),
        ("充电器|充电头", "充电器"),
        ("鼠标垫", "鼠标垫"),
        ("图书|书籍|杂志|期刊订阅", "图书"),
        ("维修服务|维修费|修理费", "维修费"),
        ("市内交通|地铁票|公共交通服务", "市内交通"),
        ("长途汽车票|公路客票|道路客运", "汽车票"),
        ("水路客票|船票", "船票"),
    ]
    if "印刷品" in stars and not re.search("装订|打印|印刷费", details):
        if re.search("图书|书籍|书店|图书馆|出版社|书城|免税", source + text):
            return "图书"
    for pattern, kind in rules:
        if re.search(pattern, details):
            return kind
    products = [
        (r"U盘|优盘", "U盘"),
        ("移动硬|移动固态硬盘", "移动硬盘"),
        ("鼠标", "鼠标"),
        ("键盘", "键盘"),
        ("显示器", "显示器"),
        ("打印机", "打印机"),
        ("笔记本电脑", "笔记本电脑"),
        ("平板电脑", "平板电脑"),
        ("硒鼓|墨盒|碳粉", "打印耗材"),
        ("复印纸|打印纸", "办公用纸"),
        ("耳机", "耳机"),
        ("摄像头", "摄像头"),
        ("扩展坞", "扩展坞"),
        ("内存条", "内存条"),
    ]
    found = [label for exp, label in products if re.search(exp, details, re.I)]
    if found:
        return found[0] if len(found) == 1 else "电脑配件"
    if "航空运输电子客票" in text:
        return "机票"
    if not stars:
        return ""
    unique = set(stars)
    if len(unique) > 1:
        return "多项商品" if len(unique) <= 6 else ""
    group = stars[0]
    if group in {
        "生产生活服务",
        "生活服务",
        "现代服务",
        "其他服务",
        "技术服务",
        "非税项目",
        "商品",
        "服务",
    }:
        match = re.search(
            r"\*" + re.escape(group) + r"\*([\u4e00-\u9fff]{2,12})(?=\d|/|$)", details
        )
        if not match:
            return ""
        group = re.sub(r"(?:项目|项|次|份|个|套|元)$", "", match[1])
    return group if re.fullmatch(r"[\u4e00-\u9fffA-Za-z]{2,14}", group) else ""
