"""Parse public POI result rows from observed native XML, not a private API."""
import xml.etree.ElementTree as ET
import re
import yaml
from pathlib import Path
from .evidence import read_capture, register_capture
from .probe import block_reason
from .store import connect, digest, rows
from .location_navigation import Candidate
from .settings import ROOT


def visible_nodes(node):
    if node.get("displayed") == "false":
        return
    yield node
    for child in node:
        yield from visible_nodes(child)


def visible_texts(node, text_class):
    if node.get("displayed") == "false":
        return []
    texts = []
    text = (node.get("text") or "").strip()
    if text and node.get("class", node.tag) == text_class:
        texts.append(text)
    for child in node:
        texts.extend(visible_texts(child, text_class))
    return texts


def load_poi_layout():
    return yaml.safe_load((ROOT/"config"/"selectors"/"native_poi_rows.yaml").read_text(encoding="utf-8"))


def normalize_public_address(value):
    """Remove only the observed distance decoration; preserve raw text elsewhere."""
    return re.sub(r'^距您\d+(?:\.\d+)?(?:km|m) \| ', '', value).removeprefix('四川省')


def parse_native_candidates(xml, districts, layout=None):
    if block_reason(xml):
        raise ValueError("blocked_capture")
    root = ET.fromstring(xml)
    layout = layout or load_poi_layout()
    # Native sampled result rows contain one name and one full address inside
    # their smallest ViewGroup. No resource-id or pixel coordinates are invented.
    prefixes = sorted(
        [(d["city_name"] + d["district_name"], d["city_code"], d["district_code"]) for d in districts],
        key=lambda x: len(x[0]), reverse=True)
    found: dict[str, Candidate] = {}
    for node in visible_nodes(root):
        if node.get("class", node.tag) != layout["row_class"]:
            continue
        texts = visible_texts(node, layout["text_class"])
        if len(texts) != 2:
            continue
        for i, raw_address in enumerate(texts):
            address = normalize_public_address(raw_address)
            matches = [p for p in prefixes if address.startswith(p[0]) and address[len(p[0]):].strip()]
            if len(matches) != 1:
                continue
            prefix, city, district = matches[0]
            label = texts[1-i]
            if not label or label == raw_address:
                continue
            key = digest("native-poi", city, district, label, raw_address)
            found.setdefault(key, Candidate(key,label,city,district,raw_address))
    return list(found.values())


def replay_poi_capture(path: Path, target_id=None):
    xml, metadata = read_capture(path)
    layout = load_poi_layout()
    if metadata.get("app_version") != layout["app_version"]:
        raise ValueError("poi_layout_app_version_unverified")
    if metadata.get("stage") not in layout["result_stages"]:
        raise ValueError("capture_is_not_poi_results")
    districts = rows("""SELECT a.code district_code,a.name district_name,c.code city_code,c.name city_name
                        FROM areas a JOIN areas c ON c.code=a.parent_code
                        WHERE a.level='district' AND c.level='city' AND c.parent_code='510000'""")
    candidates = parse_native_candidates(xml, districts, layout)
    target = rows("SELECT * FROM sampling_targets WHERE id=?", (target_id,)) if target_id else []
    if target_id and not target:
        raise ValueError("unknown_sampling_target")
    with connect() as db:
        register_capture(db,path,metadata)
        for rank, candidate in enumerate(candidates,1):
            db.execute("""INSERT OR IGNORE INTO sampling_candidates
                          (id,city_code,district_code,label,address,source_poi_id,origin,created_at)
                          VALUES(?,?,?,?,?,NULL,'live_ui',?)""",
                       (candidate.key,candidate.city_code,candidate.district_code,candidate.label,
                        candidate.address,metadata["observed_at"]))
            # A POI seen outside the requested area is evidence, never silently
            # attached to the target area.
            attached = target_id if target and (target[0]["city_code"],target[0]["district_code"]) == (
                candidate.city_code,candidate.district_code) else None
            observation = digest("poi-observation",candidate.key,path.stem,attached)
            db.execute("""INSERT OR IGNORE INTO sampling_candidate_observations
                          (id,candidate_id,evidence_id,target_id,channel,observed_at,ui_rank)
                          VALUES(?,?,?,?,?,?,?)""",
                       (observation,candidate.key,path.stem,attached,metadata["channel"],
                        metadata["observed_at"],rank))
    return {"capture_id":path.stem,"candidate_count":len(candidates),
            "delivery_verified":False,"shops_collected":0,"notice":"仅解析原生地点候选，不确认配送，不启动采集"}

