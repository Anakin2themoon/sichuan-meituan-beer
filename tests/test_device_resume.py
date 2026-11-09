"""Manual resume contracts use synthetic local captures; never touch the real device."""
from datetime import datetime, timezone, timedelta
import hashlib
import json
import pytest
import beer_system.device_gate as gate
import beer_system.evidence as evidence


def capture(tmp_path,monkeypatch,*,age=0,device="example-device",xml="<hierarchy/>"):
    monkeypatch.setattr(gate,"ROOT",tmp_path)
    monkeypatch.setattr(evidence,"ROOT",tmp_path)
    directory=tmp_path/"data"/"captures"; directory.mkdir(parents=True,exist_ok=True)
    path=directory/"example-recovery.xml"
    raw=xml.encode(); path.write_bytes(raw)
    path.with_suffix(".png").write_bytes(b"\x89PNG\r\n\x1a\nsynthetic-contract")
    metadata={"source":"live_ui","channel":"flash","device_id":device,
              "package":"example.package","app_version":"test",
              "observed_at":(datetime.now(timezone.utc)-timedelta(seconds=age)).isoformat(),
              "sha256":hashlib.sha256(raw).hexdigest(),"blocked":False}
    path.with_suffix(".json").write_text(json.dumps(metadata),encoding="utf-8")
    return path


def test_resume_requires_explicit_manual_confirmation(tmp_path):
    with pytest.raises(ValueError,match="manual_confirmation_required"):
        gate.resume_after_manual_review("example-device",tmp_path/"absent.xml","example.package")


def test_manual_resume_preserves_prior_block_and_does_not_certify_business(tmp_path,monkeypatch):
    monkeypatch.setattr(gate,"ROOT",tmp_path)
    gate.mark_blocked("example-device","previous restriction","prior-evidence")
    path=capture(tmp_path,monkeypatch)
    result=gate.resume_after_manual_review("example-device",path,"example.package",manual_confirmed=True)
    assert result=={"status":"manually_resumed","business_ui_verified":False}
    gate.assert_device_allowed("example-device")
    saved=json.loads(gate.gate_path("example-device").read_text(encoding="utf-8"))
    assert saved["previous_gate"]["reason"]=="previous restriction"


def test_stale_resume_evidence_is_rejected(tmp_path,monkeypatch):
    path=capture(tmp_path,monkeypatch,age=301)
    with pytest.raises(ValueError,match="capture_not_fresh"):
        gate.resume_after_manual_review("example-device",path,"example.package",manual_confirmed=True)


def test_other_device_cannot_clear_stop(tmp_path,monkeypatch):
    path=capture(tmp_path,monkeypatch,device="other-device")
    with pytest.raises(ValueError,match="device_or_package_mismatch"):
        gate.resume_after_manual_review("example-device",path,"example.package",manual_confirmed=True)


def test_verification_page_cannot_clear_stop(tmp_path,monkeypatch):
    path=capture(tmp_path,monkeypatch,xml='<node text="身份核实"/>')
    with pytest.raises(ValueError,match="blocked_capture"):
        gate.resume_after_manual_review("example-device",path,"example.package",manual_confirmed=True)

def test_control_plane_shows_persistent_device_stop(tmp_path,monkeypatch):
    from fastapi.testclient import TestClient
    from beer_system.app import app
    monkeypatch.setattr(gate,"ROOT",tmp_path)
    monkeypatch.setenv("ANDROID_UDID","example-device")
    gate.mark_blocked("example-device","身份核实","example-evidence")
    result=TestClient(app).get("/api/v1/system/device-state").json()
    assert result["stop_active"] is True and result["reason"]=="身份核实"


def test_stop_journal_keeps_block_and_manual_resume(tmp_path,monkeypatch):
    monkeypatch.setattr(gate,"ROOT",tmp_path)
    gate.mark_blocked("example-device","previous restriction","prior-evidence")
    path=capture(tmp_path,monkeypatch)
    gate.resume_after_manual_review("example-device",path,"example.package",manual_confirmed=True)
    events=[json.loads(line) for line in gate.gate_path("example-device").with_suffix(".events.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [event["status"] for event in events]==["blocked","manually_resumed"]


