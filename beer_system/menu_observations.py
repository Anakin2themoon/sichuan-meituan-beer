"""Observed menu cards; raw UI observations are separate from qualified beer SKUs."""
from pathlib import Path
from datetime import datetime
import json
import re
import xml.etree.ElementTree as ET
import yaml
from .settings import ROOT
from .native_poi import visible_nodes
from .evidence import read_capture,register_capture
from .store import connect,rows,digest
from .normalizer import classify_beer,money
from .probe import block_reason


def menu_profile():
    return yaml.safe_load((ROOT/"config"/"selectors"/"meituan_food_menu_observed.yaml").read_text(encoding="utf-8"))


def texts(node,cfg):
    return [(n.get("text") or "").strip() for n in visible_nodes(node)
            if n.get("class",n.tag)==cfg["leaf_class"] and (n.get("text") or "").strip()]


def price_groups(node,parents,cfg):
    groups=[]
    for currency in visible_nodes(node):
        if currency.get("text") not in cfg["currency"]:
            continue
        ancestor=parents.get(currency)
        while ancestor is not None:
            values=texts(ancestor,cfg)
            parts=[]
            if values and values[0] in cfg["currency"]:
                parts.append(values[0])
                for value in values[1:]:
                    if not re.fullmatch(r"(?:\d+(?:\.\d*)?|\.\d+|\.)",value):
                        break
                    parts.append(value)
            raw="".join(parts)
            if re.fullmatch(r"[¥￥]\d+(?:\.\d{1,2})?",raw):
                groups.append((raw,money(raw)))
                break
            if ancestor is node:
                break
            ancestor=parents.get(ancestor)
    return groups


def parse_menu_cards(xml,cfg=None):
    if block_reason(xml):
        raise ValueError("blocked_menu_capture")
    cfg=cfg or menu_profile()
    root=ET.fromstring(xml)
    parents={c:p for p in root.iter() for c in p}
    found=[];used=set()
    def is_offer_action(node):
        desc=node.get('content-desc') or ''
        return desc.startswith(cfg['add_description_prefix']) or desc in cfg.get('variant_controls',['选规格','选套餐'])
    for action in visible_nodes(root):
        if not is_offer_action(action):
            continue
        node=parents.get(action)
        for _ in range(40):
            if node is None:
                break
            if node.get("class",node.tag)==cfg["card_class"] and node.get("clickable")=="true":
                actions=[n for n in visible_nodes(node) if is_offer_action(n)]
                values=texts(node,cfg)
                if len(actions)==1 and values:
                    # A clipped card can expose only sales/amounts. Never use
                    # those as a product name or borrow from an ancestor card.
                    first=values[0]
                    if (first.startswith(cfg['sales_prefix']) or first in cfg['currency'] or
                        re.fullmatch(r'[¥￥]?\d+(?:\.\d+)?',first) or
                        first in cfg.get('variant_controls',['选规格','选套餐'])):
                        break
                    groups=price_groups(node,parents,cfg)
                    if len(groups)==1:
                        if id(node) not in used:
                            used.add(id(node))
                            name=values[0]
                            semantics="standard_display"
                            if any(label in " ".join(values) for label in cfg["conditional_labels"]):
                                semantics="new_customer_display"
                            if any(label in " ".join(values) for label in cfg["excluded_price_labels"]):
                                semantics="coupon_or_estimated_not_list_price"
                            primary=groups[0][1] if semantics!="coupon_or_estimated_not_list_price" else None
                            secondaries=[v for v in values if re.fullmatch(r"[¥￥]\d+(?:\.\d{1,2})?",v)]
                            sales=next((v for v in values if v.startswith(cfg["sales_prefix"])),None)
                            found.append({"name":name,"primary_display_price":primary,"primary_display_raw":groups[0][0],
                                          "price_semantics":semantics,"secondary_prices":secondaries,"sales_raw":sales,
                                          "beer_classification":classify_beer(name),"variant_status":"not_enumerated",
                                          "direct_add_offer":(action.get('content-desc') or '').startswith(cfg['add_description_prefix']) and not any(label in ' '.join(values) for label in cfg.get('variant_controls',['选规格','选套餐']))})
                        break
            node=parents.get(node)
    return found


def record_menu_observations(path:Path,context_path:Path,shop_id:str,confirmation_id:str,*,navigation_reviewed=False):
    if not navigation_reviewed:
        raise ValueError("navigation_context_review_required")
    cfg=menu_profile()
    xml,metadata=read_capture(path)
    context,cm=read_capture(context_path)
    for m in (metadata,cm):
        if (m["package"]!=cfg["package_name"] or m["app_version"]!=cfg["app_version"] or
            m["channel"]!="food" or m.get("activity")!=cfg["menu_activity"] or m.get("action_error")):
            raise ValueError("menu_capture_context_unverified")
    if metadata.get("stage") not in cfg["page_stages"] or cm.get("stage") not in cfg.get("context_stages",[cfg["context_stage"]]):
        raise ValueError("menu_page_stage_unverified")
    elapsed=(datetime.fromisoformat(metadata["observed_at"])-datetime.fromisoformat(cm["observed_at"])).total_seconds()
    if not 0<=elapsed<=3600 or metadata["device_id"]!=cm["device_id"]:
        raise ValueError("menu_navigation_chain_mismatch")
    shops=rows("SELECT * FROM shops WHERE id=? AND channel='food' AND origin='live_ui'",(shop_id,))
    if not shops or shops[0]["name"] not in texts(ET.fromstring(context),cfg):
        raise ValueError("menu_shop_header_mismatch")
    confirmations=rows("""SELECT lc.*,e.device_id FROM location_channel_confirmations lc
                          JOIN evidence e ON e.id=lc.evidence_id WHERE lc.id=? AND lc.channel='food'""",(confirmation_id,))
    if not confirmations or confirmations[0]["device_id"]!=metadata["device_id"]:
        raise ValueError("menu_location_confirmation_required")
    if datetime.fromisoformat(cm["observed_at"])<datetime.fromisoformat(confirmations[0]["observed_at"]):
        raise ValueError("menu_context_predates_location_confirmation")
    location=confirmations[0]["location_id"]
    if not rows("SELECT 1 FROM discoveries WHERE shop_id=? AND location_id=? AND origin='live_ui'",(shop_id,location)):
        raise ValueError("menu_shop_not_discovered_at_confirmed_location")
    cards=parse_menu_cards(xml,cfg)
    with connect() as db:
        register_capture(db,path,metadata)
        register_capture(db,context_path,cm)
        for card in cards:
            id_=digest("menu-ui",shop_id,location,path.stem,card["name"])
            db.execute("""INSERT OR IGNORE INTO menu_ui_observations
                          (id,shop_id,location_id,evidence_id,context_evidence_id,observed_at,product_name,
                           primary_display_price,primary_display_raw,price_semantics,secondary_prices_json,
                           sales_raw,beer_classification,variant_status)
                          VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                       (id_,shop_id,location,path.stem,context_path.stem,metadata["observed_at"],card["name"],
                        card["primary_display_price"],card["primary_display_raw"],card["price_semantics"],
                        json.dumps(card["secondary_prices"],ensure_ascii=False),card["sales_raw"],
                        card["beer_classification"],card["variant_status"]))
        visit=digest("menu-page-visit",shop_id,location,path.stem)
        db.execute("""INSERT OR IGNORE INTO shop_visits
                      (id,shop_id,location_id,menu_status,checked_at,end_reason,evidence_id)
                      VALUES(?,?,?,'partial_unverified_end',?,'Visible menu page only; all categories and variants not verified',?)""",
                   (visit,shop_id,location,metadata["observed_at"],path.stem))
    return {"observed_items":len(cards),"beer_items_seen":sum(c["beer_classification"]=="beer" for c in cards),
            "qualified_beer_skus_created":0,"menu_status":"partial_unverified_end"}

