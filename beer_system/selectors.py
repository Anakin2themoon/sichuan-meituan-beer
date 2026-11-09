"""Selectors can only be proposed from observed nodes; no invented resource IDs."""
import hashlib
import json
import xml.etree.ElementTree as ET
from pathlib import Path
import yaml
from .probe import block_reason


def inspect_xml(path: Path) -> dict:
    xml = path.read_text(encoding="utf-8")
    root = ET.fromstring(xml)
    candidates: dict[tuple[str, str], int] = {}
    for node in root.iter():
        for attr, strategy in (("resource-id", "id"), ("content-desc", "accessibility id")):
            value = node.get(attr)
            if value:
                key = (strategy, value)
                candidates[key] = candidates.get(key, 0) + 1
    return {"sha256": hashlib.sha256(xml.encode()).hexdigest(),
            "notice": "候选定位符仍需人工确认字段语义；输出仅限本机",
            "candidates": [{"by": k[0], "value": k[1], "matches": v}
                           for k, v in sorted(candidates.items())]}


def load_profile(path: Path, channel: str):
    profile = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(profile, dict) or profile.get("channel") != channel:
        raise ValueError("profile_channel_mismatch")
    validation = profile.get("validation", {})
    if validation.get("real_ui_verified") is not True:
        raise ValueError("real_ui_not_verified")
    if not validation.get("app_version"):
        raise ValueError("app_version_required")
    evidence = Path(validation.get("xml_file") or "")
    if not evidence.is_file() or inspect_xml(evidence)["sha256"] != validation.get("sha256"):
        raise ValueError("missing_or_changed_xml_evidence")
    if block_reason(evidence.read_text(encoding="utf-8")):
        raise ValueError("blocked_xml_evidence")
    metadata = json.loads(evidence.with_suffix(".json").read_text(encoding="utf-8"))
    if (metadata.get("source") != "live_ui" or metadata.get("blocked") or
            metadata.get("channel") != channel or
            metadata.get("package") != profile.get("package_name") or
            metadata.get("app_version") != validation.get("app_version")):
        raise ValueError("evidence_metadata_mismatch")
    for name, locator in profile.get("selectors", {}).items():
        if locator is None:
            continue
        if locator.get("by") not in {"id", "accessibility id"}:
            raise ValueError("unsupported_locator_strategy:" + name)
        candidates = inspect_xml(evidence)["candidates"]
        # Additional screens must have their own reviewed evidence, never guessed locators.
        if not any(c["by"] == locator["by"] and c["value"] == locator.get("value")
                   for c in candidates):
            raise ValueError("unobserved_locator:" + name)
    return profile

