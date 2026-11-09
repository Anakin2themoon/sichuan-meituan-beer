"""Persist a device-wide stop across channels; no automatic retry or clearing."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from .settings import ROOT
from .store import now


def gate_path(udid):
    return ROOT / "data" / "device_blocks" / (hashlib.sha256(udid.encode()).hexdigest() + ".json")


def persist_gate(path, report):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary=path.with_suffix(".tmp")
    temporary.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    temporary.replace(path)
    event={key:report.get(key) for key in ("status","reason","observed_at","evidence_id","resume_evidence_id","resume_basis")}
    with path.with_suffix(".events.jsonl").open("a",encoding="utf-8",newline="\n") as history:
        history.write(json.dumps(event,ensure_ascii=False)+"\n")


def mark_blocked(udid, reason, evidence_id):
    path = gate_path(udid)
    persist_gate(path, {"status": "blocked", "reason": reason,
                                     "evidence_id": evidence_id, "observed_at": now(),
                                     "auto_retry": False})


def assert_device_allowed(udid):
    path = gate_path(udid)
    if path.exists():
        report = json.loads(path.read_text(encoding="utf-8"))
        if report.get("status") == "blocked":
            raise RuntimeError("device_blocked_manual_review_required:" + report["reason"])
        if report.get("status") not in {"clear", "manually_resumed"}:
            raise RuntimeError("device_gate_state_unrecognized")


def resume_after_manual_review(udid, capture_path: Path, expected_package, *, manual_confirmed=False):
    """An explicit human recovery confirmation plus fresh, unblocked local evidence.

    This permits controlled navigation again; it does not certify merchant
    access, address delivery, or menu coverage.
    """
    from .evidence import read_capture
    if not manual_confirmed:
        raise ValueError("manual_confirmation_required")
    _, metadata = read_capture(capture_path)
    if metadata["device_id"] != udid or metadata["package"] != expected_package:
        raise ValueError("manual_review_device_or_package_mismatch")
    observed = datetime.fromisoformat(metadata["observed_at"])
    age = (datetime.now(timezone.utc) - observed).total_seconds()
    if not 0 <= age <= 300:
        raise ValueError("manual_review_capture_not_fresh")
    path = gate_path(udid)
    previous = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    if previous and observed <= datetime.fromisoformat(previous["observed_at"]):
        raise ValueError("manual_review_predates_block")
    report = {"status": "manually_resumed", "observed_at": now(), "auto_retry": False,
              "resume_evidence_id": capture_path.stem, "business_ui_verified": False,
              "resume_basis": "user_confirmed_current_normal_ui_and_fresh_unblocked_capture",
              "previous_gate": previous}
    persist_gate(path,report)
    return {"status":report["status"],"business_ui_verified":False}

