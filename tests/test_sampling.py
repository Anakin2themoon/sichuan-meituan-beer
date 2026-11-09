import pytest
from beer_system.location_navigation import (
    AddressTarget, AddressScreen, Candidate, NativeLocationNavigator, MockNativeAddressUI,
)
from beer_system.sampling import seed_sampling_plan, sampling_plan
from beer_system.store import rows

TARGET = AddressTarget("510100","成都市","510104","锦江区","成都市 锦江区 商场","flash")


def test_confirmed_city_empty_search_does_not_choose_cached_candidates():
    ui=MockNativeAddressUI({'initial':AddressScreen('<home/>'),
        'picker':AddressScreen('<picker/>',city_code='510100'),
        'results':AddressScreen('<empty/>',city_code='510100',empty_search_results=True,
            candidates=[Candidate('stale','旧地点','510100','510104','旧地址')])})
    result=NativeLocationNavigator(ui).select(TARGET)
    assert result['status']=='public_poi_not_found'
    assert not any(a[0]=='choose' for a in ui.actions)


def ui_factory():
    candidate = Candidate("a","示例公共地点","510100","510104","成都市锦江区示例道路（非真实）")
    return MockNativeAddressUI({
        "initial": AddressScreen("<home/>"),
        "picker": AddressScreen("<picker/>", city_code="510300"),
        "city": AddressScreen("<city/>", city_code="510100"),
        "results": AddressScreen("<results/>", candidates=[candidate]),
        "selected": AddressScreen("<selected/>", city_code="510100", district_code="510104",
                                  channel="flash", selected_label=candidate.label, deliverable=True),
    })


def test_seed_is_idempotent_queries_are_not_addresses():
    assert seed_sampling_plan()["targets_created"] == 183
    assert seed_sampling_plan()["targets_created"] == 0
    plan = sampling_plan()
    assert len(plan["city_groups"]) == 21 and plan["run_count"] == 366 and plan["ready_count"] == 0
    assert rows("SELECT count(*) n FROM locations")[0]["n"] == 0
    assert rows("SELECT count(*) n FROM jobs")[0]["n"] == 0


def test_additional_slots_are_separate_queries():
    seed_sampling_plan()
    seed_sampling_plan(("commercial","residential","supplement"))
    assert sampling_plan()["run_count"] == 183 * 3 * 2


def test_mock_confirmation_is_never_live():
    ui = ui_factory()
    result = NativeLocationNavigator(ui).select(TARGET)
    assert result["status"] == "simulated_address_confirmed"
    assert not result["live_verified"]
    assert ("select_city","510100","成都市") in ui.actions


def test_same_district_name_in_wrong_city_cannot_be_chosen():
    ui = ui_factory()
    ui.screens["results"].candidates = [Candidate("wrong","地点","511000","511002","内江市市中区")]
    result = NativeLocationNavigator(ui).select(TARGET)
    assert result["status"] == "needs_review"
    assert not any(isinstance(a,tuple) and a[0]=="choose" for a in ui.actions)


@pytest.mark.parametrize("field,value", [("channel","food"),("deliverable",None),("deliverable",False)])
def test_channel_delivery_requires_positive_ui_evidence(field,value):
    ui = ui_factory()
    setattr(ui.screens["selected"],field,value)
    assert NativeLocationNavigator(ui).select(TARGET)["status"] == "address_selected_delivery_unverified"


def test_selected_poi_must_be_read_back():
    ui = ui_factory()
    ui.screens["selected"].selected_label = "另一个地点"
    assert NativeLocationNavigator(ui).select(TARGET)["reason"] == "selected_address_readback_mismatch"


def test_real_captcha_words_stop_before_any_action():
    ui = ui_factory()
    ui.screens["initial"].xml = '<node text="身份核实 请向右滑动滑块验证"/>'
    result = NativeLocationNavigator(ui).select(TARGET)
    assert result["status"] == "blocked" and result["auto_retry"] is False
    assert ui.actions == []


def test_navigation_is_bounded():
    result = NativeLocationNavigator(ui_factory(),max_steps=1).select(TARGET)
    assert result["status"] == "partial" and result["reason"] == "navigation_step_limit"


def test_multiple_real_region_candidates_are_a_sampling_pool():
    ui = ui_factory()
    ui.screens["results"].candidates.append(Candidate("b","另一公共地点","510100","510104","成都市锦江区另一示例道路"))
    assert NativeLocationNavigator(ui).select(TARGET)["status"] == "simulated_address_confirmed"


def test_ambiguous_identity_is_not_selected():
    ui = ui_factory()
    ui.screens["results"].candidates.append(Candidate("a","不同名称","510100","510104","成都市锦江区不同道路"))
    assert NativeLocationNavigator(ui).select(TARGET)["reason"] == "candidate_identity_ambiguous"


def test_exact_public_point_query_preferred_over_nearby_locker():
    from dataclasses import replace
    ui=ui_factory()
    ui.screens['results'].candidates.insert(0,Candidate('locker','示例公共地点入口外卖柜','510100','510104','成都市锦江区示例柜地址'))
    result=NativeLocationNavigator(ui).select(replace(TARGET,query='示例公共地点'))
    assert result['status']=='simulated_address_confirmed'
    assert ('choose','a') in ui.actions

def test_h403_page_is_blocked_but_product_code_is_not():
    from beer_system.probe import block_reason
    assert block_reason('<node text="云端数据错误 联系客服 H403##EXAMPLE#0000"/>') == "platform_access_error_H403"
    assert block_reason('<node text="商品 H403 啤酒"/>') is None


def test_device_block_is_persistent_and_shared_by_channel(tmp_path, monkeypatch):
    import beer_system.device_gate as gate
    monkeypatch.setattr(gate, "ROOT", tmp_path)
    gate.mark_blocked("example-avd","platform_access_error_H403","example-evidence")
    with pytest.raises(RuntimeError,match="device_blocked_manual_review_required"):
        gate.assert_device_allowed("example-avd")
    assert gate.gate_path("example-avd").is_file()
    gate.assert_device_allowed("other-avd")


def test_sampling_api_creates_queries_without_starting_device():
    from fastapi.testclient import TestClient
    from beer_system.app import app
    client = TestClient(app)
    assert client.post("/api/v1/sampling/plan",json={"slots":["commercial"]}).json()["channel_runs"] == 366
    result = client.get("/api/v1/sampling/plan").json()
    assert result["run_count"] == 366 and result["ready_count"] == 0
    assert client.post("/api/v1/sampling/plan",json={"slots":["unsupported"]}).status_code == 422
    assert rows("SELECT count(*) n FROM jobs")[0]["n"] == 0


