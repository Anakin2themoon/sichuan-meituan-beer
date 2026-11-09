"""Evidence-backed food-channel address confirmation and shop registry.

Only the observed native home/category activities are accepted. Order history
and homepage promotion prices are never treated as product price facts.
"""
from collections import Counter
from datetime import datetime
from pathlib import Path
import re
import xml.etree.ElementTree as ET
import yaml

from .settings import ROOT
from .evidence import read_capture, register_capture
from .native_poi import visible_nodes
from .store import connect, rows, digest
from .normalizer import parse_sales


def profile():
    return yaml.safe_load((ROOT/"config"/"selectors"/"meituan_food_observed.yaml").read_text(encoding="utf-8"))


def food_channel_visible(root,config):
    identifiers=set(config.get('channel_icon_ids',[]))|{config['channel_icon_id']}
    return any(n.get('resource-id') in identifiers and
               (n.get('text') or n.get('content-desc'))==config['channel_icon_description'] for n in visible_nodes(root))


def node_texts(node, leaf_class=None):
    result=[]
    for child in visible_nodes(node):
        if leaf_class and child.get("class",child.tag)!=leaf_class:
            continue
        value=(child.get("text") or "").strip()
        if value:
            result.append(value)
    return result


def parse_food_shop_cards(xml, config=None):
    config=config or profile()
    root=ET.fromstring(xml)
    parents={child:parent for parent in root.iter() for child in parent}
    found=[]
    used=set()
    pattern=r"^"+re.escape(config["shop_sales_prefix"])+r"\s*\d[\d,]*\+?$"
    for leaf in visible_nodes(root):
        if not re.fullmatch(pattern,(leaf.get("text") or "").strip()):
            continue
        node=parents.get(leaf)
        for _ in range(40):
            if node is None:
                break
            if (node.get("class",node.tag)==config["card_class"] and node.get("clickable")=="true"):
                texts=node_texts(node,config["leaf_class"])
                monthly=[text for text in texts if re.fullmatch(pattern,text)]
                if texts and len(monthly)==1:
                    name=texts[0]
                    is_title=(name not in config["excluded_card_first_text"] and
                              not re.fullmatch(r"\d+(?:\.\d+)?",name) and
                              not re.fullmatch(pattern,name))
                    if is_title:
                        if id(node) not in used:
                            used.add(id(node))
                            complete=(name.count("（")==name.count("）") and name.count("(")==name.count(")") and
                                      not name.endswith(("…","...")))
                            delivery=[text for text in texts if any(w in text for w in config["delivery_markers"])]
                            found.append({"name":name,"sales_raw":monthly[0],
                                          "delivery_raw":" | ".join(delivery) or None,
                                          "name_status":"observed" if complete else "partial_visible_name"})
                        break
            node=parents.get(node)
    return found


def checked_capture(path, config):
    xml,metadata=read_capture(path)
    if (metadata["package"]!=config["package_name"] or metadata["app_version"]!=config["app_version"] or
            metadata["channel"]!="food" or metadata.get("action_error")):
        raise ValueError("food_capture_context_unverified")
    return xml,metadata


def confirm_food_location(home_path:Path,poi_path:Path,location_id:str,target_id:str):
    config=profile()
    home,hm=checked_capture(home_path,config)
    poi,pm=checked_capture(poi_path,config)
    if hm.get("stage")!=config["home_stage"] or hm.get("activity")!=config["home_activity"]:
        raise ValueError("food_home_not_verified")
    if pm.get("stage") not in config.get("poi_stages",[config["poi_stage"]]) or pm.get("activity")!=config["poi_activity"]:
        raise ValueError("food_poi_page_not_verified")
    if hm["device_id"]!=pm["device_id"] or datetime.fromisoformat(pm["observed_at"])>datetime.fromisoformat(hm["observed_at"]):
        raise ValueError("poi_home_capture_chain_mismatch")
    locations=rows("SELECT * FROM locations WHERE id=? AND source='live_ui'",(location_id,))
    targets=rows("SELECT * FROM sampling_targets WHERE id=?",(target_id,))
    if not locations or not targets:
        raise ValueError("unknown_live_location_or_target")
    location,target=locations[0],targets[0]
    if (location["city_code"],location["district_code"])!=(target["city_code"],target["district_code"]):
        raise ValueError("location_target_area_mismatch")
    city=rows("SELECT name FROM areas WHERE code=?",(location["city_code"],))[0]["name"]
    county=rows("SELECT name FROM areas WHERE code=?",(location["district_code"],))[0]["name"]
    from .native_poi import normalize_public_address
    expected_address=normalize_public_address(location["address"] or "")
    if not expected_address.startswith(city+county):
        raise ValueError("location_full_region_unverified")
    pr=ET.fromstring(poi)
    city_labels={city,city.removesuffix('市')}|{alias for alias,code in config.get("observed_city_aliases",{}).items() if code==location["city_code"]}
    if not city_labels.intersection(node_texts(pr)):
        raise ValueError("poi_search_city_not_confirmed")
    parents={c:p for p in pr.iter() for c in p}
    labels=[n for n in visible_nodes(pr) if n.get("class",n.tag)==config["poi_row_class"] and n.get("text")==location["label"]]
    if len(labels)!=1:
        raise ValueError("poi_label_ambiguous")
    node=parents.get(labels[0])
    matched=False
    for _ in range(8):
        if node is None:
            break
        texts=node_texts(node)
        if len(texts)==2 and location["label"] in texts and any(normalize_public_address(t)==expected_address for t in texts):
            matched=True
            break
        node=parents.get(node)
    if not matched:
        raise ValueError("poi_name_address_not_same_row")
    hr=ET.fromstring(home)
    headers=[n for n in visible_nodes(hr) if n.get("resource-id")==config["address_id"]]
    if len(headers)!=1:
        raise ValueError("food_address_header_missing")
    header=(headers[0].get("text") or headers[0].get("content-desc") or "").removesuffix(config["address_suffix"])
    if header!=location["label"]:
        raise ValueError("food_address_readback_mismatch")
    if not food_channel_visible(hr,config):
        raise ValueError("food_channel_not_confirmed")
    cards=parse_food_shop_cards(home,config)
    if not any(card["delivery_raw"] and "配送" in card["delivery_raw"] for card in cards):
        raise ValueError("delivery_shop_list_not_visible")
    confirmation=digest("channel-location",location_id,"food",home_path.stem)
    with connect() as db:
        register_capture(db,home_path,hm)
        register_capture(db,poi_path,pm)
        db.execute("""INSERT OR IGNORE INTO location_channel_confirmations
                      (id,location_id,channel,evidence_id,poi_evidence_id,observed_at) VALUES(?,?,'food',?,?,?)""",
                   (confirmation,location_id,home_path.stem,poi_path.stem,hm["observed_at"]))
        run=db.execute("SELECT id FROM sampling_runs WHERE target_id=? AND channel='food'",(target_id,)).fetchone()
        if not run:
            raise ValueError("food_sampling_run_missing")
        db.execute("""UPDATE sampling_runs SET status='address_confirmed',location_id=?,evidence_id=?,
                      reason=NULL,updated_at=? WHERE id=?""",(location_id,home_path.stem,hm["observed_at"],run["id"]))
        if not db.execute("SELECT 1 FROM sampling_events WHERE run_id=? AND state='address_confirmed' AND evidence_id=?",
                          (run["id"],home_path.stem)).fetchone():
            db.execute("""INSERT INTO sampling_events(run_id,state,reason,evidence_id,created_at)
                          VALUES(?,'address_confirmed','native address and delivery list read back',?,?)""",
                       (run["id"],home_path.stem,hm["observed_at"]))
    return {"confirmation_id":confirmation,"location_id":location_id,"channel":"food","address_confirmed":True}


def register_food_directory(path:Path,confirmation_id:str):
    config=profile()
    xml,metadata=checked_capture(path,config)
    allowed={(stage,config["home_activity"]) for stage in config.get("home_directory_stages",[config["home_stage"]])}
    allowed.update((stage,config["directory_activity"]) for stage in config["directory_stages"])
    if (metadata.get("stage"),metadata.get("activity")) not in allowed:
        raise ValueError("not_a_verified_food_directory")
    confirmations=rows("""SELECT lc.*,e.device_id FROM location_channel_confirmations lc
                          JOIN evidence e ON e.id=lc.evidence_id WHERE lc.id=? AND lc.channel='food'""",(confirmation_id,))
    if not confirmations or confirmations[0]["device_id"]!=metadata["device_id"]:
        raise ValueError("channel_location_confirmation_required")
    confirmed=confirmations[0]
    elapsed=(datetime.fromisoformat(metadata["observed_at"])-datetime.fromisoformat(confirmed["observed_at"])).total_seconds()
    if not 0<=elapsed<=900:
        raise ValueError("directory_outside_confirmed_navigation_window")
    cards=parse_food_shop_cards(xml,config)
    names=Counter(" ".join(card["name"].split()) for card in cards)
    shop_ids=[]
    with connect() as db:
        register_capture(db,path,metadata)
        for index,card in enumerate(cards):
            normalized=" ".join(card["name"].split())
            ambiguous=names[normalized]>1
            shop=digest("ui-shop","food",confirmed["location_id"],normalized,
                        path.stem if ambiguous else "",index if ambiguous else "")
            db.execute("""INSERT OR IGNORE INTO shops
                          (id,channel,platform_shop_id,name,address,identity_confidence,beer_status,origin,created_at)
                          VALUES(?,'food',NULL,?,NULL,'low','unknown','live_ui',?)""",
                       (shop,card["name"],metadata["observed_at"]))
            db.execute("""INSERT OR IGNORE INTO discoveries(shop_id,location_id,entrypoint,observed_at,origin)
                          VALUES(?,?,?,?,'live_ui')""",
                       (shop,confirmed["location_id"],metadata["stage"],metadata["observed_at"]))
            observation=digest("shop-ui-observation",shop,confirmed["location_id"],path.stem)
            status="ambiguous_same_name" if ambiguous else card["name_status"]
            db.execute("""INSERT OR IGNORE INTO shop_ui_observations
                          (id,shop_id,location_id,evidence_id,observed_at,name_raw,sales_raw,delivery_raw,name_status,entrypoint)
                          VALUES(?,?,?,?,?,?,?,?,?,?)""",
                       (observation,shop,confirmed["location_id"],path.stem,metadata["observed_at"],
                        card["name"],card["sales_raw"],card["delivery_raw"],status,metadata["stage"]))
            sales=parse_sales(card["sales_raw"],scope="shop")
            db.execute("""INSERT OR IGNORE INTO sales
                          (id,sku_id,shop_id,location_id,observed_at,raw_text,scope,time_window,exact_value,lower_bound,origin)
                          VALUES(?,NULL,?,?,?,?,?,?,?,?, 'live_ui')""",
                       (digest("shop-ui-sales",observation),shop,confirmed["location_id"],metadata["observed_at"],
                        sales["raw_text"],sales["scope"],sales["time_window"],sales["exact_value"],sales["lower_bound"]))
            shop_ids.append(shop)
    return {"registered_shops":len(shop_ids),"shop_ids":shop_ids,"prices_collected":0,
            "menu_status":"not_visited","coverage_status":"partial_visible_directory"}

