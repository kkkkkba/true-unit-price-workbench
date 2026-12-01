#!/usr/bin/env python3
"""Python 3.9+ | stdlib only | python scripts/compare.py input.json --output result.md"""
import argparse
import datetime as dt
import html
import json
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path


CENT = Decimal("0.01")
UNITS = {
    "mg": ("mass", Decimal("0.001")),
    "g": ("mass", Decimal("1")),
    "kg": ("mass", Decimal("1000")),
    "ml": ("volume", Decimal("1")),
    "l": ("volume", Decimal("1000")),
    "件": ("count", Decimal("1")),
    "个": ("count", Decimal("1")),
    "包": ("package-包", Decimal("1")),
    "瓶": ("package-瓶", Decimal("1")),
    "盒": ("package-盒", Decimal("1")),
}


def number(value, label, positive=False):
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        raise ValueError(label + " 必须是十进制数")
    try:
        result = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError(label + " 不是有效数字") from exc
    if not result.is_finite() or result < 0 or (positive and result == 0):
        raise ValueError(label + " 必须为有限" + ("正数" if positive else "非负数"))
    if result > Decimal("1000000000") or result.as_tuple().exponent < -9:
        raise ValueError(label + " 超出支持的金额/精度范围")
    return result


def money(value):
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def instant(value):
    if not isinstance(value, str):
        raise ValueError("时间必须是带时区的 ISO 字符串")
    try:
        result = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("时间格式错误：" + value) from exc
    if result.utcoffset() is None:
        raise ValueError("时间必须包含时区")
    return result


def coupon_result(coupon, base, now):
    if not isinstance(coupon, dict):
        raise ValueError("券必须是对象")
    name = str(coupon["name"])
    if type(coupon["eligible"]) is not bool:
        raise ValueError(name + " eligible 必须为布尔值")
    minimum = number(coupon["min_spend"], name + " 门槛")
    kind = coupon["kind"]
    if kind == "cash":
        discount = number(coupon["amount"], name + " 减免")
    elif kind == "rate":
        rate = number(coupon["pay_rate"], name + " 折扣", positive=True)
        if rate > 1:
            raise ValueError("pay_rate 应在 0 到 1 之间，例如九折用 0.9")
        discount = base * (1 - rate)
        if "max_discount" in coupon:
            discount = min(discount, number(coupon["max_discount"], name + " 折扣上限"))
    else:
        raise ValueError("券类型只支持 cash / rate，叠加规则需另行核对")
    start = dt.date.fromisoformat(coupon["start"]) if "start" in coupon else None
    end = dt.date.fromisoformat(coupon["end"]) if "end" in coupon else None
    expires = instant(coupon["expires_at"]) if "expires_at" in coupon else None
    if start and end and end < start:
        raise ValueError(name + " 有效期起止颠倒")
    if not coupon["eligible"]:
        return Decimal(0), name + "：不满足适用资格"
    if start and now.date() < start:
        return Decimal(0), name + "：尚未生效"
    if (end and now.date() > end) or (expires and now >= expires):
        return Decimal(0), name + "：已过期"
    if base < minimum:
        return Decimal(0), name + "：差 ¥" + format(money(minimum - base), ".2f") + " 达门槛，未凑单"
    return min(base, money(discount)), None


def compare(data):
    if not isinstance(data, dict):
        raise ValueError("输入必须是 JSON 对象")
    now = instant(data["as_of"])
    options = data["options"]
    if not isinstance(options, list) or not options or len(options) > 200:
        raise ValueError("options 必须包含 1–200 个购买选项")
    rows, identities = [], set()
    for option in options:
        if not isinstance(option, dict):
            raise ValueError("商品选项必须是对象")
        name = str(option["name"])
        group = str(option["comparison_group"]).strip()
        if not name.strip() or not group or (group, name) in identities:
            raise ValueError("商品名/比较组应非空且同组商品名唯一")
        identities.add((group, name))
        unit = str(option["unit"]).lower()
        if unit not in UNITS:
            raise ValueError("不支持单位：" + unit)
        dimension, factor = UNITS[unit]
        amount = number(option["amount"], name + " 每包装含量", positive=True)
        packs = number(option["packs"], name + " 包装数", positive=True)
        if packs != packs.to_integral_value() or packs > 10000:
            raise ValueError("packs 必须是 1–10000 的整数")
        price = number(option["price"], name + " 单包装价格")
        shipping = money(number(option["shipping"], name + " 运费"))
        direct = money(number(option["direct_discount"], name + " 直接优惠"))
        subtotal = money(price * packs)
        if direct > subtotal:
            raise ValueError(name + " 直接优惠超过商品小计")
        base = subtotal - direct
        coupons = option["coupons"]
        if not isinstance(coupons, list) or len(coupons) > 100:
            raise ValueError("coupons 必须是列表，最多 100 张；无券使用 []")
        discount, chosen, notes = Decimal(0), "无券", []
        for coupon in coupons:
            value, note = coupon_result(coupon, base, now)
            if note:
                notes.append(note)
            if value > discount:
                discount, chosen = value, str(coupon["name"])
        total = base - discount + shipping
        quantity = amount * packs * factor
        reference = Decimal(100) if dimension in ("mass", "volume") else Decimal(1)
        unit_price = total / quantity * reference
        label = {"mass": "100g", "volume": "100ml", "count": "件"}.get(dimension, unit)
        if dimension.startswith("package-"):
            notes.append("仅比较每包装价格；不同净含量请改用 g/ml")
        rows.append({
            "name": name, "group": group, "dimension": dimension, "label": label,
            "subtotal": subtotal, "direct": direct, "discount": discount,
            "shipping": shipping, "total": total, "quantity": quantity,
            "unit_price": unit_price, "coupon": chosen, "notes": notes,
        })
    return now, sorted(rows, key=lambda row: (row["group"], row["dimension"], row["unit_price"], row["total"]))


def escape(value):
    return html.escape(str(value)).replace("|", "&#124;").replace("\r", " ").replace("\n", " ")


def report(now, rows):
    lines = ["# 券后真价：购物比较报告", "", "计算时点：" + now.isoformat(), "",
             "口径：商品小计 − 直接优惠 − 一张有效券 + 运费；不凑单，不默认叠券。", ""]
    groups = {}
    for row in rows:
        groups.setdefault((row["group"], row["dimension"]), []).append(row)
    for (group, _), items in groups.items():
        best = items[0]
        cheapest = min(items, key=lambda row: row["total"])
        lines += ["## " + escape(group) + "（每 " + best["label"] + " 比较）", "",
                  "最低单价：**" + escape(best["name"]) + "**，本单 ¥" + format(best["total"], ".2f")
                  + "，约 ¥" + format(money(best["unit_price"]), ".2f") + "/" + best["label"] + "。",
                  "最低总支出：" + escape(cheapest["name"]) + "，¥" + format(cheapest["total"], ".2f") + "。", "",
                  "| 商品 | 商品小计 | 直接优惠 | 有效券 | 券减免 | 运费 | 到手总价 | 统一单价 |",
                  "|---|---:|---:|---|---:|---:|---:|---:|"]
        for row in items:
            lines.append("| " + " | ".join([
                escape(row["name"]), format(row["subtotal"], ".2f"), format(row["direct"], ".2f"),
                escape(row["coupon"]), format(row["discount"], ".2f"), format(row["shipping"], ".2f"),
                format(row["total"], ".2f"), format(money(row["unit_price"]), ".2f") + "/" + row["label"],
            ]) + " |")
        lines += ["", "### 可复算明细", ""]
        for row in items:
            lines.append("- " + escape(row["name"]) + "：" + format(row["subtotal"], ".2f") + " − "
                         + format(row["direct"], ".2f") + " − " + format(row["discount"], ".2f")
                         + " + " + format(row["shipping"], ".2f") + " = ¥" + format(row["total"], ".2f")
                         + "；标准含量 " + format(row["quantity"], "f") + "，所用券：" + escape(row["coupon"]) + "。")
            lines.extend("  - " + escape(note) for note in row["notes"])
        lines.append("")
    lines += ["结论依据输入价格、适用资格与券规则；实际下单前核对结算页。规格可比不代表品质、口味或材质可替代。", ""]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="离线比较券后到手单价，不凑单")
    parser.add_argument("input", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        data = json.loads(args.input.read_text(encoding="utf-8-sig"))
        now, rows = compare(data)
        content = report(now, rows)
        if args.output:
            if args.output.resolve() == args.input.resolve():
                raise ValueError("输出路径须与输入路径不同")
            if args.output.exists():
                raise ValueError("输出文件已存在，请指定新路径以保留旧结果")
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(content, encoding="utf-8")
            print("REPORT=" + str(args.output.resolve()))
            print("OPTIONS=" + str(len(rows)))
        else:
            print(content)
    except (ValueError, KeyError, TypeError, OSError) as exc:
        parser.exit(2, "输入校验失败：" + str(exc) + "\n")


if __name__ == "__main__":
    main()
