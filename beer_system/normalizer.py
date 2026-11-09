"""Conservative beer identification: ambiguous products are NOT asserted as beer."""
import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any

POSITIVE = ("啤酒", "精酿", "白啤", "黑啤", "黄啤", "鲜啤", "扎啤", "生啤", "无醇啤酒", "IPA", "拉格", "世涛")
NEGATIVE = ("白酒", "黄酒", "料酒", "啤酒鸭", "啤酒鱼", "啤酒杯", "开瓶器", "啤酒瓶回收", "啤酒味饮料", "啤酒风味饮料", "啤酒酵母", "啤酒花", "啤酒肚")
BRANDS = ("雪花", "勇闯天涯", "青岛", "崂山", "百威", "乌苏", "哈尔滨", "燕京", "珠江", "乐堡", "喜力", "嘉士伯", "福佳", "科罗娜", "1664", "朝日", "麒麟", "罗斯福", "鹅岛", "督威", "重庆", "山城")

def classify_beer(name: str) -> str:
    s = (name or "").strip()
    if not s:
        return "unknown"
    # Search copy for ice accessories can mention "啤酒" without selling beer.
    # A beer/ice mixed item stays reviewable rather than becoming a unit quote.
    if any(word in s for word in ('食用冰块', '冰块杯', '冰杯')):
        has_drink_volume = re.search(r'\d+(?:\.\d+)?\s*(?:ml|毫升|升|L)(?![a-z])', s, re.I)
        return 'review' if has_drink_volume and any(x.lower() in s.lower() for x in POSITIVE) else 'non_beer'
    if any(x in s for x in NEGATIVE):
        return "non_beer"
    if any(x.lower() in s.lower() for x in POSITIVE):
        return "beer"
    # A brand alone is ambiguous: store for review, do not count as beer.
    if any(x.lower() in s.lower() for x in BRANDS):
        return "review"
    return "non_beer"

def get_brand(name: str) -> str | None:
    for brand in BRANDS:
        if brand.lower() in (name or "").lower():
            return brand
    return None

def get_packaging(name: str) -> tuple[int | None, int | None, bool]:
    text = (name or "").replace("毫升", "ml").replace("ＭＬ", "ml")
    m = re.search(r"(\d+(?:\.\d+)?)\s*(ml|mL|ML|升|L)(?![a-z])", text, re.I)
    volume = None
    if m:
        n = Decimal(m.group(1))
        volume = int(n * (1000 if m.group(2).lower() in ("l", "升") else 1))
    pack = 1 if volume else None
    patterns = [
        r"(?:ml|毫升|ML|升|L)\s*[/xX×*]\s*(\d+)\s*(?:听|罐|瓶|支|个)?",
        r"(?:ml|毫升|ML|升|L)\s*(\d+)\s*(?:听|罐|瓶|支)(?:装)?",
        r"(?:\b|^)(\d+)\s*(?:听|罐|瓶|支)(?:装|/件|/箱)?",
    ]
    for p in patterns:
        z = re.search(p, text, re.I)
        if z and volume:
            q = int(z.group(1))
            if 1 <= q <= 120:
                pack = q
                break
    bundle = any(w in text for w in ("套餐", "混装", "搭配", "买一送", "赠送", "组合"))
    return volume, pack, bundle

def money(v: Any) -> str | None:
    if v is None or str(v).strip() == "":
        return None
    try:
        d = Decimal(re.sub(r"[¥￥,元\s]", "", str(v)))
        if not d.is_finite() or d < 0:
            return None
        return str(d.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    except (InvalidOperation, ValueError):
        return None

def unit_500ml(price: Any, volume_ml: int | None, pack_count: int | None, bundle: bool = False) -> str | None:
    if price is None or not volume_ml or not pack_count or bundle:
        return None
    try:
        return str((Decimal(str(price)) * 500 / (volume_ml * pack_count)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP))
    except (InvalidOperation, ZeroDivisionError):
        return None

def parse_sales(raw: str | None, scope: str = "unknown") -> dict:
    raw = (raw or "").strip()
    m = re.search(r"(?:月售|月销|销量)\s*(\d[\d,]*)(\s*\+)?", raw)
    exact = lower = None
    if m:
        n = int(m.group(1).replace(",", ""))
        if m.group(2):
            lower = n
        else:
            exact = n
    return {"raw_text": raw, "scope": scope, "exact_value": exact,
            "lower_bound": lower, "time_window": "month" if "月" in raw else "unknown"}
