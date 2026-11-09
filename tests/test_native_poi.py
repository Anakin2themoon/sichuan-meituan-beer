"""Synthetic XML/PNG contracts in an isolated DB; no emulator or live reports."""
import hashlib
import json
from pathlib import Path
import pytest
import beer_system.evidence as evidence
from beer_system.native_poi import parse_native_candidates, replay_poi_capture
from beer_system.store import rows
from beer_system.sampling import seed_sampling_plan

DISTRICTS = [
    {"city_name":"成都市","district_name":"锦江区","city_code":"510100","district_code":"510104"},
    {"city_name":"自贡市","district_name":"自流井区","city_code":"510300","district_code":"510302"},
]


def row(label,address,visible=True):
    flag="" if visible else ' displayed="false"'
    return f'<android.view.ViewGroup{flag}><android.widget.FrameLayout><android.widget.TextView text="{label}"/></android.widget.FrameLayout><android.view.ViewGroup><android.widget.TextView text="{address}"/></android.view.ViewGroup></android.view.ViewGroup>'


def make_capture(tmp_path,monkeypatch,xml,legacy=False):
    monkeypatch.setattr(evidence,"ROOT",tmp_path)
    directory=tmp_path/"data"/"captures"; directory.mkdir(parents=True)
    path=directory/"synthetic-contract.xml"
    original=xml.encode()
    path.write_bytes(original.replace(b"\n",b"\r\n") if legacy else original)
    # Minimal synthetic PNG signature for transport validation only.
    path.with_suffix(".png").write_bytes(b"\x89PNG\r\n\x1a\n"+"synthetic test image".encode())
    metadata={"source":"live_ui","channel":"flash","device_id":"synthetic-contract-device",
              "package":"synthetic.contract","app_version":"12.68.402","observed_at":"2026-11-06T01:00:00+08:00",
              "stage":"native_poi_results","blocked":False,
              "sha256":hashlib.sha256(original).hexdigest()}
    path.with_suffix(".json").write_text(json.dumps(metadata),encoding="utf-8")
    return path,metadata


def test_card_scoping_and_dedup():
    xml="<hierarchy>"+row("示例甲","成都市锦江区示例路1号")+row("示例乙","成都市锦江区示例路2号")+"</hierarchy>"
    parsed=parse_native_candidates(xml,DISTRICTS)
    assert len(parsed)==2 and [p.label for p in parsed]==["示例甲","示例乙"]
    assert parsed[0].address=="成都市锦江区示例路1号"


def test_hidden_parent_hides_children():
    xml="<hierarchy>"+row("不可见","成都市锦江区示例路",False)+"</hierarchy>"
    assert parse_native_candidates(xml,DISTRICTS)==[]


def test_missing_city_is_never_inferred_from_query():
    xml="<hierarchy>"+row("地点","锦江区示例路1号")+"</hierarchy>"
    assert parse_native_candidates(xml,DISTRICTS)==[]


def test_observed_distance_decoration_preserves_raw_and_requires_full_region():
    address='距您4.8km | 四川省成都市锦江区示例路1号'
    parsed=parse_native_candidates('<hierarchy>'+row('公共地点',address)+'</hierarchy>',DISTRICTS)
    assert len(parsed)==1 and parsed[0].address==address
    assert parsed[0].district_code=='510104'
    missing='距您953m | 锦江区示例路1号'
    assert parse_native_candidates('<hierarchy>'+row('地点',missing)+'</hierarchy>',DISTRICTS)==[]


def test_poi_replay_does_not_confirm_delivery_or_create_locations(tmp_path,monkeypatch):
    seed_sampling_plan()
    target=rows("SELECT id FROM sampling_targets WHERE district_code=? AND slot=?",("510104","commercial"))[0]["id"]
    xml="<hierarchy>"+row("示例甲","成都市锦江区示例路1号")+row("示例乙","自贡市自流井区示例路2号")+"</hierarchy>"
    path,_=make_capture(tmp_path,monkeypatch,xml)
    assert replay_poi_capture(path,target)["candidate_count"]==2
    replay_poi_capture(path,target)
    assert rows("SELECT count(*) n FROM sampling_candidates")[0]["n"]==2
    assert rows("SELECT count(*) n FROM sampling_candidate_observations")[0]["n"]==2
    assert rows("SELECT count(*) n FROM sampling_candidate_observations WHERE target_id IS NOT NULL")[0]["n"]==1
    assert rows("SELECT count(*) n FROM locations")[0]["n"]==0
    assert rows("SELECT count(*) n FROM prices")[0]["n"]==0
    assert rows("SELECT count(*) n FROM sampling_runs WHERE status!='planned'")[0]["n"]==0


def test_legacy_windows_newline_recovery_is_hash_checked(tmp_path,monkeypatch):
    xml='<hierarchy>\r\n'+row("示例","成都市锦江区示例路1号")+'\r\n</hierarchy>'
    path,_=make_capture(tmp_path,monkeypatch,xml,legacy=True)
    actual,metadata=evidence.read_capture(path)
    assert actual==xml and metadata["serialization"]=="verified_legacy_windows_newlines"
    path.write_bytes(path.read_bytes().replace("示例路".encode(),"其他路".encode()))
    with pytest.raises(ValueError,match="capture_sha256_mismatch"):
        evidence.read_capture(path)


@pytest.mark.parametrize("change,error",[
    ({"source":"synthetic"},"capture_is_not_live_ui"),
    ({"blocked":True},"blocked_capture"),
    ({"observed_at":"2026-11-06T01:00:00"},"capture_time_requires_timezone"),
    ({"screenshot_sha256":"bad"},"capture_screenshot_sha256_mismatch"),
])
def test_provenance_gate(tmp_path,monkeypatch,change,error):
    path,metadata=make_capture(tmp_path,monkeypatch,"<hierarchy/>")
    metadata.update(change)
    path.with_suffix(".json").write_text(json.dumps(metadata),encoding="utf-8")
    with pytest.raises(ValueError,match=error):
        evidence.read_capture(path)


def test_old_false_block_flag_cannot_override_current_xml(tmp_path,monkeypatch):
    path,_=make_capture(tmp_path,monkeypatch,'<node text="身份核实 滑块验证"/>')
    with pytest.raises(ValueError,match="blocked_capture"):
        evidence.read_capture(path)


def test_wrong_screen_stage_never_becomes_poi_results(tmp_path,monkeypatch):
    path,metadata=make_capture(tmp_path,monkeypatch,"<hierarchy/>")
    metadata["stage"]="home"
    path.with_suffix(".json").write_text(json.dumps(metadata),encoding="utf-8")
    with pytest.raises(ValueError,match="capture_is_not_poi_results"):
        replay_poi_capture(path)


def test_candidate_api_is_explicitly_unverified():
    from fastapi.testclient import TestClient
    from beer_system.app import app
    result=TestClient(app).get("/api/v1/sampling/candidates").json()
    assert result["data"]==[] and result["meta"]["delivery_verified"] is False

def test_unseen_app_version_requires_new_layout_evidence(tmp_path,monkeypatch):
    path,metadata=make_capture(tmp_path,monkeypatch,"<hierarchy/>")
    metadata["app_version"]="unverified-next-version"
    path.with_suffix(".json").write_text(json.dumps(metadata),encoding="utf-8")
    with pytest.raises(ValueError,match="poi_layout_app_version_unverified"):
        replay_poi_capture(path)


