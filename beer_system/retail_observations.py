"""Reviewed retail UI evidence awaiting its own channel/address confirmation.

Requested capture channel is not proof of the actual business channel. These
tables deliberately have no path into qualified products, prices or coverage.
"""
from datetime import datetime
from pathlib import Path
import json
import re
import xml.etree.ElementTree as ET
import yaml
from .settings import ROOT
from .native_poi import visible_nodes
from .probe import block_reason
from .normalizer import money, classify_beer
from .evidence import read_capture, register_capture
from .store import connect, digest


def profile():
    return yaml.safe_load((ROOT/"config"/"selectors"/"meituan_retail_observed.yaml").read_text(encoding="utf-8"))


def leaf_texts(node, cfg):
    return [(n.get("text") or "").strip() for n in visible_nodes(node)
            if n.get("class",n.tag)==cfg["leaf_class"] and (n.get("text") or "").strip()]


def safe_root(xml):
    if block_reason(xml):
        raise ValueError("blocked_retail_capture")
    return ET.fromstring(xml)


def display_price(values, cfg=None):
    cfg=cfg or profile()
    amount=r"\d+(?:\.\d{1,2})?"
    limited=r"^(前|第|买)(\d+)(件|瓶|罐|听|桶)[¥￥]("+amount+r")(?:/(件|瓶|罐|听|桶))?(?:\s+[¥￥]("+amount+r"))?$"
    candidates=[]; secondaries=[]; unit_prices=[]
    excluded=any(label in value for label in cfg["excluded_price_labels"] for value in values)
    for value in values:
        limited_match=re.fullmatch(limited,value)
        if limited_match:
            prefix,count,_,price,unit,secondary=limited_match.groups()
            semantics='multi_buy_unit_display' if prefix=='买' else 'quantity_limited_display'
            candidates.append((money(price),value,semantics,int(count),unit))
            if secondary:
                secondaries.append("¥"+secondary)
        elif pair:=re.fullmatch(r"[¥￥]("+amount+r")\s+[¥￥]("+amount+r")",value):
            candidates.append((money(pair.group(1)),value,'standard_display',None,None))
            secondaries.append('¥'+pair.group(2))
        elif re.fullmatch(r"[¥￥]"+amount,value):
            if candidates:
                secondaries.append(value)
            else:
                candidates.append((money(value),value,"standard_display",None,None))
        elif re.fullmatch(r"每[^¥￥\s]+[¥￥]"+amount,value):
            unit_prices.append(value)
    # Multiple primary price regions, or conditional labels we cannot interpret,
    # are review evidence only. Never substitute a unit/coupon price.
    result={"display_price":None,"display_price_raw":None,"price_semantics":"unresolved",
            "quantity_limit":None,"price_unit":None,"secondary_prices":secondaries,"unit_prices":unit_prices}
    if len(candidates)==1:
        p,raw,semantics,limit,unit=candidates[0]
        result.update(display_price=None if excluded else p,display_price_raw=raw,
                      price_semantics="conditional_not_qualified" if excluded else semantics,
                      quantity_limit=limit,price_unit=unit)
    return result


def parse_retail_header(xml,cfg=None):
    cfg=cfg or profile();root=safe_root(xml)
    matches=[]
    for node in visible_nodes(root):
        if node.get("class",node.tag)!=cfg["group_class"]:
            continue
        values=leaf_texts(node,cfg)
        if (len(values)==5 and cfg.get('header_identity_only_observed')
            and values[0] and values[1]=='综合分' and values[3]=='月售'
            and re.fullmatch(r'\d+(?:\.\d+)?',values[2]) and re.fullmatch(r'\d+\+?',values[4])):
            # Observed compact branch header; delivery is absent, not zero.
            matches.append(values)
            continue
        if (len(values)>=7 and cfg.get('header_delivery_prefix_observed')
            and values[1]=='综合分' and values[3]=='月售'
            and re.fullmatch(r'\d+(?:\.\d+)?',values[2]) and re.fullmatch(r'\d+\+?',values[4])
            and values[5] in cfg.get('header_delivery_labels',['美团专送']) and re.fullmatch(r'\d+分钟',values[6])):
            # Service-level/anniversary decorations follow the same complete
            # identity prefix. Ancestor copies normalise to one header tuple.
            matches.append(values[:7]);continue
        if (len(values)==6 and cfg.get('header_without_delivery_observed')
            and values[1]=='综合分' and values[3]=='月售' and values[5]=='商家服务水平'
            and re.fullmatch(r'\d+(?:\.\d+)?',values[2]) and re.fullmatch(r'\d+\+?',values[4])):
            matches.append(values)
            continue
        required=[marker for marker in cfg['header_markers'] if marker!='美团专送']
        if len(values)==7 and cfg.get('header_without_service_level_observed'):
            required=[marker for marker in required if marker!='商家服务水平']
        if (len(values) in (7,8) and (len(values)==8 or cfg.get('header_without_service_level_observed'))
            and all(marker in values for marker in required) and values[1]==cfg['header_markers'][0]
            and values[3]=='月售' and re.fullmatch(r'\d+(?:\.\d+)?',values[2])
            and re.fullmatch(r'\d+\+?',values[4]) and re.fullmatch(r'\d+分钟',values[6])
            and values[5] in cfg.get('header_delivery_labels',['美团专送'])):
            matches.append(values)
    unique={tuple(v) for v in matches}
    unique={v for v in unique if not (len(v)==5 and any(len(w)>5 and w[:5]==v for w in unique))}
    if len(unique)!=1:
        raise ValueError("retail_shop_header_unverified")
    values=list(unique.pop())
    return {"shop_name_raw":values[0],"shop_sales_raw":"月售"+values[4],
            "delivery_raw":None if len(values) in (5,6) else values[5]+" | "+values[6]}


def parse_retail_cards(xml,cfg=None):
    cfg=cfg or profile();root=safe_root(xml);found=[]
    for listing in visible_nodes(root):
        if listing.get("class",listing.tag)!=cfg["list_class"]:
            continue
        for row in listing:
            if row.get("class",row.tag)!=cfg["row_class"]:
                continue
            values=leaf_texts(row,cfg)
            if len(values)<2:
                continue
            price=display_price(values,cfg)
            # Product rows are direct RecyclerView FrameLayouts in this sample.
            # Preserve unpriced clipped products too; they are collection gaps.
            # An observed price printed inside the product image precedes its
            # title in AX order. Do not lose a beer card behind that price.
            beer_titles=[v for v in values if classify_beer(v)=='beer']
            name=beer_titles[0] if beer_titles else values[0]
            found.append({"product_name_raw":name,"beer_classification":classify_beer(name),
                          **price,"sales_raw":next((v for v in values if re.fullmatch(r"月售\d+\+?",v)),None),
                          "variant_trigger_visible":cfg["variant_trigger"] in values})
    return found


def parse_retail_variants(xml,cfg=None,*,require_quantity=True):
    cfg=cfg or profile();root=safe_root(xml);values=leaf_texts(root,cfg)
    if not values or cfg["cart_label"] not in values or (require_quantity and cfg["quantity_label"] not in values):
        raise ValueError("retail_variant_dialog_unverified")
    parents={c:p for p in root.iter() for c in p};groups=[]
    for label in visible_nodes(root):
        match=re.fullmatch(r"(.+?)\s*\((\d+)\)",(label.get("text") or "").strip())
        if not match:
            continue
        heading=label.get("text").strip();node=parents.get(label)
        for _ in range(12):
            if node is None:
                break
            children=leaf_texts(node,cfg)
            if len(children)>1:
                # The smallest containing group must contain exactly this one
                # heading, not the whole dialog or another attribute group.
                if children[0]!=heading or any(re.fullmatch(r".+?\s*\(\d+\)",v) for v in children[1:]):
                    break
                options=children[1:]
                groups.append({"name":match.group(1).strip(),"declared_count":int(match.group(2)),"options":options})
                break
            node=parents.get(node)
    if not groups:
        raise ValueError("variant_groups_not_visible")
    beer_titles=[v for v in values if classify_beer(v)=='beer']
    name=beer_titles[0] if beer_titles else values[0]
    return {"product_name_raw":name,"groups":groups,
            "all_options_visible":all(len(g["options"])==g["declared_count"] for g in groups),
            **display_price(values,cfg),"stock_raw":next((v for v in values if re.fullmatch(r"仅剩\d+件",v)),None),
            "selection_status":"not_exposed_in_xml"}


def record_retail_pages(context_path:Path, page_paths:list[Path], *, navigation_reviewed=False):
    if not navigation_reviewed:
        raise ValueError("retail_navigation_review_required")
    if not page_paths or len(page_paths)>100:
        raise ValueError("retail_page_count_requires_1_to_100")
    cfg=profile();context,cm=read_capture(context_path)
    if cm.get("stage") not in cfg["context_stages"]:
        raise ValueError("retail_context_stage_unverified")
    header=parse_retail_header(context,cfg)
    captures:list[tuple[Path,dict,list[dict]|None,dict|None]]=[(context_path,cm,None,None)]
    for path in page_paths:
        xml,m=read_capture(path)
        if m.get("stage") in cfg["menu_stages"]:
            cards=parse_retail_cards(xml,cfg);variant=None
            if not cards:
                raise ValueError("retail_menu_cards_not_visible")
        elif m.get("stage") in cfg["variant_stages"]:
            cards=None;variant=parse_retail_variants(xml,cfg)
        else:
            raise ValueError("retail_page_stage_unverified")
        captures.append((path,m,cards,variant))
    for _,m,_,_ in captures:
        if (m["package"]!=cfg["package_name"] or m["app_version"]!=cfg["app_version"] or
                m.get("activity")!=cfg["activity"] or m.get("action_error") or m["device_id"]!=cm["device_id"]):
            raise ValueError("retail_capture_context_unverified")
        elapsed=(datetime.fromisoformat(m["observed_at"])-datetime.fromisoformat(cm["observed_at"])).total_seconds()
        if not 0<=elapsed<=3600:
            raise ValueError("retail_navigation_window_mismatch")
    session=digest("retail-review",context_path.stem)
    with connect() as db:
        for path,m,_,_ in captures:
            register_capture(db,path,m)
        db.execute("""INSERT OR IGNORE INTO retail_ui_sessions
                      VALUES(?,?,?,?,?,'supplemental_product_search','unverified','unverified','partial_unverified_end')""",
                   (session,header["shop_name_raw"],cm["device_id"],context_path.stem,cm["observed_at"]))
        for path,m,cards,variant in captures[1:]:
            for card in cards or []:
                db.execute("""INSERT OR IGNORE INTO retail_ui_observations
                              VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                           (digest("retail-card",session,path.stem,card["product_name_raw"]),session,path.stem,m["observed_at"],
                            card["product_name_raw"],card["beer_classification"],card["display_price"],card["display_price_raw"],
                            card["price_semantics"],card["quantity_limit"],card["price_unit"],
                            json.dumps(card["secondary_prices"],ensure_ascii=False),json.dumps(card["unit_prices"],ensure_ascii=False),
                            card["sales_raw"],int(card["variant_trigger_visible"])))
            if variant:
                v=variant
                db.execute("""INSERT OR IGNORE INTO retail_variant_observations VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                           (digest("retail-variant",session,path.stem),session,path.stem,m["observed_at"],v["product_name_raw"],
                            json.dumps(v["groups"],ensure_ascii=False),int(v["all_options_visible"]),v["display_price"],
                            v["display_price_raw"],v["price_semantics"],v["quantity_limit"],v["price_unit"],
                            json.dumps(v["secondary_prices"],ensure_ascii=False),v["stock_raw"],v["selection_status"]))
    return {"session_id":session,"menu_cards":sum(len(cards or []) for _,_,cards,_ in captures),
            "variant_snapshots":sum(v is not None for _,_,_,v in captures),"qualified_beer_skus_created":0,
            "channel_verified":False,"location_verified":False,"menu_status":"partial_unverified_end"}
