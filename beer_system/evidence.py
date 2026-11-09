"""Local capture provenance validation, reused by offline replay and live adapters."""
import hashlib
import json
from datetime import datetime
from pathlib import Path
from .settings import ROOT
from .probe import block_reason


def read_capture(path: Path):
    path = path.resolve()
    if not path.is_relative_to((ROOT / "data" / "captures").resolve()):
        raise ValueError("capture_outside_local_evidence_directory")
    raw = path.read_bytes()
    metadata = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
    if metadata.get("source") != "live_ui":
        raise ValueError("capture_is_not_live_ui")
    expected = metadata.get("sha256")
    stored_sha256 = hashlib.sha256(raw).hexdigest()
    if expected == stored_sha256:
        captured_bytes = raw
        serialization = "exact_bytes"
    else:
        # Legacy Path.write_text on Windows inserted one CR before each LF.
        # Reverse that single, known serialization step, accepting it ONLY if
        # the recovered bytes match the hash recorded at capture time.
        recovered = raw.replace(b"\r\n", b"\n")
        if expected != hashlib.sha256(recovered).hexdigest():
            raise ValueError("capture_sha256_mismatch")
        captured_bytes = recovered
        serialization = "verified_legacy_windows_newlines"
    xml = captured_bytes.decode("utf-8")
    metadata = {**metadata, "stored_sha256": stored_sha256, "serialization": serialization}
    if metadata.get("blocked") or block_reason(xml):
        raise ValueError("blocked_capture")
    if metadata.get("channel") not in {"flash", "food"} or not all(
        metadata.get(key) for key in ("device_id", "package", "app_version", "observed_at")
    ):
        raise ValueError("capture_metadata_incomplete")
    observed = datetime.fromisoformat(metadata["observed_at"])
    if observed.utcoffset() is None:
        raise ValueError("capture_time_requires_timezone")
    screenshot = path.with_suffix(".png")
    if not screenshot.is_file():
        raise ValueError("capture_screenshot_missing")
    screenshot_bytes = screenshot.read_bytes()
    if not screenshot_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("capture_screenshot_invalid")
    if metadata.get("screenshot_sha256") and metadata["screenshot_sha256"] != hashlib.sha256(screenshot_bytes).hexdigest():
        raise ValueError("capture_screenshot_sha256_mismatch")
    return xml, metadata


def register_capture(db, path, metadata):
    path = path.resolve()
    values = (path.stem, metadata["channel"], metadata["device_id"], metadata["observed_at"],
              path.relative_to(ROOT).as_posix(), path.with_suffix(".png").relative_to(ROOT).as_posix(),
              metadata["sha256"], None, "live_ui")
    existing = db.execute("SELECT sha256,channel,source FROM evidence WHERE id=?", (path.stem,)).fetchone()
    if existing and (existing["sha256"], existing["channel"], existing["source"]) != (
            metadata["sha256"], metadata["channel"], "live_ui"):
        raise ValueError("capture_registry_conflict")
    db.execute("""INSERT OR IGNORE INTO evidence
                  (id,channel,device_id,created_at,xml_path,screenshot_path,sha256,block_reason,source)
                  VALUES(?,?,?,?,?,?,?,?,?)""", values)

