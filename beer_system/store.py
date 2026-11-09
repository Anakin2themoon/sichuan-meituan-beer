"""SQLite MVP store. Schema designed for a future PostgreSQL migration."""
import csv
import hashlib
import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
from .settings import ROOT, db_path
from .normalizer import classify_beer, get_brand, get_packaging, money, parse_sales, unit_500ml

def now() -> str:
    return datetime.now(timezone.utc).astimezone(ZoneInfo("Asia/Shanghai")).isoformat(timespec="seconds")

def digest(*parts: object) -> str:
    return hashlib.sha256("\x1f".join(str(p or "") for p in parts).encode()).hexdigest()[:24]

@contextmanager
def connect():
    path = db_path(); path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=20)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=20000")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

def init_db():
    with connect() as c:
        c.executescript((ROOT / "db" / "001_core_sqlite.sql").read_text(encoding="utf-8"))
        c.executescript((ROOT / "db" / "002_sampling_plan_sqlite.sql").read_text(encoding="utf-8"))
        c.executescript((ROOT / "db" / "003_sampling_candidates_sqlite.sql").read_text(encoding="utf-8"))
        c.executescript((ROOT / "db" / "004_live_ui_observations_sqlite.sql").read_text(encoding="utf-8"))
        c.executescript((ROOT / "db" / "005_menu_ui_observations_sqlite.sql").read_text(encoding="utf-8"))
        c.executescript((ROOT / "db" / "006_retail_review_sqlite.sql").read_text(encoding="utf-8"))
        c.executescript((ROOT / "db" / "007_merchant_exports_sqlite.sql").read_text(encoding="utf-8"))
        c.executescript((ROOT / "db" / "008_province_collection_sqlite.sql").read_text(encoding="utf-8"))
        c.executescript((ROOT / "db" / "009_collection_runtime_sqlite.sql").read_text(encoding="utf-8"))
        c.executescript((ROOT / "db" / "010_menu_variants_sqlite.sql").read_text(encoding="utf-8"))
        c.executescript((ROOT / "db" / "011_search_snapshots_sqlite.sql").read_text(encoding="utf-8"))
        c.executescript((ROOT / "db" / "012_flash_city_observations_sqlite.sql").read_text(encoding="utf-8"))
        c.executescript((ROOT / "db" / "013_price_pairs_city_runs_sqlite.sql").read_text(encoding="utf-8"))
        c.executescript((ROOT / "db" / "014_price_quality_sqlite.sql").read_text(encoding="utf-8"))
        c.executescript((ROOT / "db" / "015_flash_shop_discoveries_sqlite.sql").read_text(encoding="utf-8"))
        c.executescript((ROOT / "db" / "016_flash_store_menu_sqlite.sql").read_text(encoding="utf-8"))
        c.executescript((ROOT / "db" / "017_flash_store_categories_sqlite.sql").read_text(encoding="utf-8"))
        c.executescript((ROOT / "db" / "018_flash_native_city_proof_sqlite.sql").read_text(encoding="utf-8"))
        c.executescript((ROOT / "db" / "019_flash_search_navigation_sqlite.sql").read_text(encoding="utf-8"))
        from .native_context_migration import upgrade_native_context
        upgrade_native_context(c)
        cities = json.loads((ROOT / "config" / "sichuan_cities.json").read_text(encoding="utf-8"))
        c.execute("INSERT OR IGNORE INTO areas(code,name,parent_code,level) VALUES('510000','四川省',NULL,'province')")
        for a in cities:
            c.execute("INSERT OR IGNORE INTO areas(code,name,parent_code,level) VALUES(?,?,?,'city')", (a["code"],a["name"],"510000"))
        with (ROOT / "config" / "sichuan_183_counties_2025.csv").open(encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                c.execute("INSERT OR IGNORE INTO areas(code,name,parent_code,level) VALUES(?,?,?,'district')",(r["code"],r["name"],r["city_code"]))

def add_location(label: str, city_code="510100", district_code: str | None = None,
                 address: str | None = None, origin="manual", status="unverified", lat=None, lon=None):
    key = digest("location",city_code,district_code,label,address)
    with connect() as c:
        c.execute("INSERT OR IGNORE INTO locations(id,label,city_code,district_code,address,source,status,lat,lon,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",(key,label,city_code,district_code,address,origin,status,lat,lon,now()))
    return key

def ingest_products(blob: dict, origin="user_import") -> dict:
    """Only classify explicit beer as beer; keep white-spirit samples quarantined."""
    if origin not in {"fixture","synthetic","user_import","live_ui","public_web","third_party_authorized"}:
        raise ValueError("invalid origin")
    city = blob.get("city") or "成都市"  # empty city is treated as Chengdu pilot input
    city_names = json.loads((ROOT/"config"/"sichuan_cities.json").read_text(encoding="utf-8"))
    city_code = next((a["code"] for a in city_names if city in (a["name"], a["name"].removesuffix("市")) or a["name"].startswith(city)), None)
    if city_code is None:
        raise ValueError(f"未知市州：{city}。请提供四川21市州中可核验的城市名称")
    label = blob.get("location_label") or (city + "-导入坐标")
    location = add_location(label=label, city_code=city_code, origin=origin,
            status="unverified",lat=blob.get("latitude"),lon=blob.get("longitude"))
    counts = {"received":0,"beers":0,"excluded":0,"needs_review":0,"prices":0,"location_id":location}
    with connect() as c:
        for i, item in enumerate(blob.get("products",[])):
            counts["received"] += 1
            name = str(item.get("name") or item.get("product_name") or "").strip()
            category = classify_beer(name)
            if category == "non_beer" or category == "unknown":
                counts["excluded"] += 1; continue
            if category == "review":
                counts["needs_review"] += 1
            channel = item.get("channel") or blob.get("channel") or "flash"
            if channel not in {"flash","food"}:
                continue
            shop_name = str(item.get("store") or item.get("shop_name") or "未命名商家")
            shop_address = item.get("shop_address") or ""
            shop_id = str(item.get("shop_id") or "")
            # Without address or platform id, do not cross-location merge shops.
            key = digest("shop", channel, shop_id or shop_name, shop_address, "" if shop_id or shop_address else location)
            c.execute("INSERT OR IGNORE INTO shops(id,channel,platform_shop_id,name,address,identity_confidence,beer_status,origin,created_at) VALUES(?,?,?,?,?,?,?,?,?)",(key,channel,shop_id or None,shop_name,shop_address or None,"high" if shop_id else "low","visible_beer" if category=="beer" else "unknown",origin,now()))
            c.execute("INSERT OR IGNORE INTO discoveries(shop_id,location_id,entrypoint,observed_at,origin) VALUES(?,?,?,?,?)",(key,location,"import",now(),origin))
            volume,pack,bundle = get_packaging(name)
            sku_ref = str(item.get("sku_id") or "")
            variant = str(item.get("variant_label") or "")
            sku = digest("sku",key,sku_ref or name,volume,pack,variant)
            p = money(item.get("price") if "price" in item else item.get("current_display_price"))
            original=money(item.get("original_price"))
            c.execute("""INSERT OR IGNORE INTO products(id,shop_id,source_spu_id,source_sku_id,name,brand,volume_ml,pack_count,is_bundle,category,origin,created_at)
                         VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",(sku,key,str(item.get("spu_id") or "") or None,sku_ref or None,name,get_brand(name),volume,pack,int(bundle),category,origin,now()))
            if category != "beer":
                rid=digest("review",sku,"category")
                c.execute("INSERT OR IGNORE INTO reviews(id,type,entity_id,reason,status,created_at) VALUES(?,?,?,?,?,?)",(rid,"product",sku,"仅凭品牌无法确认是啤酒","open",now()))
            if p is not None:
                observed = blob.get("fetched_at") or now()
                snap_id=digest("price",sku,location,origin,observed,p)
                c.execute("""INSERT OR IGNORE INTO prices(id,sku_id,location_id,observed_at,current_price,strikethrough_price,list_price,price_per_500ml,origin,confidence)
                             VALUES(?,?,?,?,?,?,?,?,?,?)""",(snap_id,sku,location,observed,p,original,None,unit_500ml(p,volume,pack,bundle),origin,"imported"))
                counts["prices"] += c.execute("SELECT changes()").fetchone()[0]
            sales = str(item.get("sales") or "")
            if sales:
                s = parse_sales(sales, scope="unknown")
                id_=digest("sales",sku,location,blob.get("fetched_at"),sales,origin)
                c.execute("INSERT OR IGNORE INTO sales(id,sku_id,shop_id,location_id,observed_at,raw_text,scope,time_window,exact_value,lower_bound,origin) VALUES(?,?,?,?,?,?,?,?,?,?,?)",(id_,sku,key,location,blob.get("fetched_at") or now(),s["raw_text"],s["scope"],s["time_window"],s["exact_value"],s["lower_bound"],origin))
            if category == "beer":
                counts["beers"] += 1
    return counts

def seed_demo():
    init_db()
    sample=json.loads((ROOT/"fixtures"/"synthetic_beer_cases.json").read_text(encoding="utf-8"))
    return ingest_products(sample,origin="synthetic")

def rows(sql: str, args=()):
    with connect() as c:
        return [dict(x) for x in c.execute(sql,args).fetchall()]

def page_bounds(page: int, size: int):
    return max(1,min(page,100000)), max(1,min(size,200))

def claim_next_job():
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        job=c.execute("SELECT * FROM jobs WHERE status='queued' ORDER BY created_at LIMIT 1").fetchone()
        if not job: return None
        c.execute("UPDATE jobs SET status='running', updated_at=? WHERE id=? AND status='queued'",(now(),job["id"]))
        return dict(job)
