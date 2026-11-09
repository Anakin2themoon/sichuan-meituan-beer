import json
from pathlib import Path
import pytest
from beer_system.collector import (
    Page, Blocked, MockDeviceController, BoundedShopDiscoverer,
    BoundedMenuEnumerator, AppiumDeviceController, MockLocationNavigator,
)
from beer_system.diagnostics import parse_devices
from beer_system.device_lock import device_lock
from beer_system.probe import parse_xml_text
from beer_system.selectors import inspect_xml, load_profile


def test_appium_class_tags_are_read():
    assert parse_xml_text('<hierarchy><android.widget.TextView text="雪花啤酒"/></hierarchy>')[0]["text"] == "雪花啤酒"


def test_device_states_not_confused():
    rows = parse_devices("List of devices attached\nemulator-5554 offline\nemulator-5556 device model:x\nabc unauthorized\n")
    assert [r["state"] for r in rows] == ["offline", "device", "unauthorized"]


def test_discovery_dedup_and_explicit_end_includes_nonbeer_shop():
    device = MockDeviceController({"shops": [
        Page("<a/>", [{"key": "1", "name": "饭店"}]),
        Page("<b/>", [{"key": "1", "name": "饭店"}, {"key": "2", "name": "便利店"}], True)]})
    result = BoundedShopDiscoverer(device).discover()
    assert result["status"] == "complete" and len(result["rows"]) == 2


def test_stall_never_proves_end():
    device = MockDeviceController({"shops": [Page("<a/>")]})
    result = BoundedShopDiscoverer(device).discover()
    assert result["status"] == "partial_unverified_end"
    assert result["reason"] == "repeated_page" and len(device.actions) == 1


def test_step_limit():
    device = MockDeviceController({"shops": [Page("<a/>"), Page("<b/>"), Page("<c/>")]})
    result = BoundedShopDiscoverer(device, 2).discover()
    assert result["reason"] == "step_limit" and len(device.actions) == 2


def test_block_stops_without_scroll():
    device = MockDeviceController({"shops": [Page("<p>拒绝访问</p>")]})
    with pytest.raises(Blocked):
        BoundedShopDiscoverer(device).discover()
    assert not device.actions


def test_all_categories_end_required():
    device = MockDeviceController({
        "menu": [Page("<m/>", categories=["酒水", "主食"], categories_end=True)],
        "酒水": [Page("<beer/>", [{"key": "beer", "name": "啤酒"}], True)],
        "主食": [Page("<rice/>", [{"key": "rice", "name": "米饭"}], True)],
    })
    result = BoundedMenuEnumerator(device).enumerate()
    assert result["status"] == "complete" and len(result["products"]) == 2


@pytest.mark.parametrize("gap", ["variants", "parse"])
def test_end_marker_does_not_hide_gaps(gap):
    device = MockDeviceController({
        "menu": [Page("<m/>", categories=["酒水"], categories_end=True)],
        "酒水": [Page("<end/>", end=True, unresolved_variants=gap == "variants", parse_errors=gap == "parse")],
    })
    assert BoundedMenuEnumerator(device).enumerate()["status"] == "partial_unverified_end"


def test_no_categories_is_partial_even_with_menu_end():
    device = MockDeviceController({"menu": [Page("<end/>", end=True)]})
    assert BoundedMenuEnumerator(device).enumerate()["status"] == "partial_unverified_end"


def test_category_catalog_not_proven():
    device = MockDeviceController({"menu": [Page("<m/>", categories=["酒水"])],
                                   "酒水": [Page("<end/>", end=True)]})
    assert BoundedMenuEnumerator(device).enumerate()["status"] == "partial_unverified_end"


def test_conflicting_sku_prices_require_review():
    device = MockDeviceController({"shops": [Page("<1/>", [{"key": "x", "name": "甲"}]),
                                             Page("<2/>", [{"key": "x", "name": "乙"}], True)]})
    assert BoundedShopDiscoverer(device).discover()["status"] == "partial_unverified_end"


def test_native_location_confirmation():
    assert MockLocationNavigator("采样点甲").confirm("采样点甲")
    assert not MockLocationNavigator("采样点甲").confirm("采样点乙")


def test_mutex_released_after_error():
    with pytest.raises(ValueError):
        with device_lock("synthetic-avd"):
            with pytest.raises(RuntimeError, match="device_busy"):
                with device_lock("synthetic-avd"):
                    pass
            raise ValueError()
    with device_lock("synthetic-avd"):
        pass


def test_selector_candidates_are_observed_not_guessed(tmp_path):
    path = tmp_path / "sample.xml"
    path.write_text('<hierarchy><node resource-id="synthetic/name"/><node resource-id="synthetic/name"/></hierarchy>')
    report = inspect_xml(path)
    assert report["candidates"] == [{"by": "id", "value": "synthetic/name", "matches": 2}]


def test_unverified_selector_profile_refused(tmp_path):
    path = tmp_path / "profile.yaml"
    path.write_text("channel: flash\nvalidation:\n  real_ui_verified: false\n")
    with pytest.raises(ValueError, match="real_ui_not_verified"):
        load_profile(path, "flash")


def test_real_reader_scopes_price_to_card():
    class Driver:
        current_package = "synthetic.package"
        page_source = '<hierarchy><node resource-id="card"><node resource-id="name" text="雪花啤酒"/><node resource-id="price" text="¥9.90"/></node><node resource-id="coupon" text="¥1"/></hierarchy>'
    selectors = {name: {"by": "id", "value": value} for name, value in
                 [("product_card", "card"), ("product_name", "name"), ("product_price", "price")]}
    device = AppiumDeviceController(Driver(), {"package_name": "synthetic.package", "selectors": selectors,
                                              "validation": {"real_ui_verified": True}})
    assert device.read("menu").rows[0]["current_display_price"] == "9.90"


def test_unknown_package_blocks():
    class Driver:
        current_package = "other"
    with pytest.raises(Blocked):
        AppiumDeviceController(Driver(), {"package_name": "synthetic", "validation": {"real_ui_verified": True}})


@pytest.mark.parametrize("channel", ["flash", "food"])
def test_offline_per_shop_collection_is_isolated(channel):
    from beer_system.collector_demo import collect_demo
    from beer_system.store import rows
    report = collect_demo(channel)
    assert report["origin"] == "synthetic" and report["channel"] == channel
    assert len(report["visits"]) == 2
    assert all(v["status"] == "complete" for v in report["visits"])
    assert report["visits"][1]["beer_status"] == "no_beer_found_completed"
    assert rows("SELECT COUNT(*) n FROM prices")[0]["n"] == 0


def test_profile_requires_matching_real_evidence(tmp_path):
    import yaml
    xml = tmp_path / "page.xml"
    xml.write_text('<hierarchy><node resource-id="observed"/></hierarchy>', encoding="utf-8")
    metadata = {"source": "synthetic", "channel": "flash", "package": "synthetic.package", "app_version": "1"}
    xml.with_suffix(".json").write_text(json.dumps(metadata), encoding="utf-8")
    profile = {"channel": "flash", "package_name": "synthetic.package",
               "selectors": {"shop_card": {"by": "id", "value": "observed"}},
               "validation": {"real_ui_verified": True, "app_version": "1",
                              "xml_file": str(xml), "sha256": inspect_xml(xml)["sha256"]}}
    path = tmp_path / "profile.yaml"
    path.write_text(yaml.safe_dump(profile), encoding="utf-8")
    with pytest.raises(ValueError, match="evidence_metadata_mismatch"):
        load_profile(path, "flash")
    # The following is a local synthetic metadata contract test, not live evidence.
    metadata["source"] = "live_ui"
    xml.with_suffix(".json").write_text(json.dumps(metadata), encoding="utf-8")
    assert load_profile(path, "flash")["channel"] == "flash"
    xml.write_text("<changed/>", encoding="utf-8")
    with pytest.raises(ValueError, match="missing_or_changed_xml_evidence"):
        load_profile(path, "flash")


