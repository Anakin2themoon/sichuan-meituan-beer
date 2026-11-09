"""Evidence-first pilot actions; one observed locator per invocation, never retry blocked."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import time
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from appium import webdriver
from appium.options.android import UiAutomator2Options
from beer_system.device_lock import device_lock
from beer_system.probe import block_reason, parse_xml_text
from beer_system.store import now
from beer_system.diagnostics import command
from beer_system.device_gate import assert_device_allowed, mark_blocked
from beer_system.ui_actions import fill_unique_edit_text

parser = argparse.ArgumentParser()
parser.add_argument("--package", required=True)
parser.add_argument("--channel", choices=["flash", "food"], required=True)
parser.add_argument("--stage", required=True)
parser.add_argument("--expected-activity", help="Refuse actions after an unexpected navigation transition")
parser.add_argument("--click-by", choices=["id", "accessibility id", "text", "class name", "xpath"])
parser.add_argument("--value")
parser.add_argument("--back", action="store_true")
parser.add_argument("--text")
parser.add_argument("--class-name")
parser.add_argument("--scroll-by", choices=["id","accessibility id","class name","xpath"])
parser.add_argument("--scroll-value")
parser.add_argument("--direction", choices=["down","up"],default="down")
parser.add_argument("--submit-search", action="store_true")
parser.add_argument("--gesture-click", action="store_true", help="Use an element-scoped native clickGesture for reviewed non-responsive controls")
a = parser.parse_args()
udid = os.environ["ANDROID_UDID"]
opts = UiAutomator2Options().load_capabilities({
    "platformName": "Android", "appium:automationName": "UiAutomator2",
    "appium:udid": udid, "appium:noReset": True, "appium:newCommandTimeout": 90,
})
with device_lock(udid):
    if a.click_by or a.back or a.scroll_by:
        assert_device_allowed(udid)
    driver = webdriver.Remote(os.getenv("APPIUM_URL", "http://127.0.0.1:4723"), options=opts)
    try:
        driver.update_settings({"waitForIdleTimeout": 2000, "disableIdLocatorAutocompletion": True})
        before = driver.page_source
        reason = block_reason(before)
        action_error = None
        can_scroll_more = None
        if driver.current_package != a.package:
            action_error = "unexpected_package"
        elif a.expected_activity and driver.current_activity != a.expected_activity:
            action_error = "unexpected_activity"
        elif reason and (a.click_by or a.back or a.scroll_by):
            action_error = "blocked:" + reason
        elif a.click_by:
            by = a.click_by
            value = a.value
            if by == "text":
                by = "-android uiautomator"
                value = "new UiSelector().text(" + json.dumps(value, ensure_ascii=False) + ")"
            if a.class_name and a.click_by not in {"id", "accessibility id", "text"}:
                raise ValueError("class_filter_requires_id_description_or_text")
            if a.class_name:
                method = {"id":"resourceId","accessibility id":"description","text":"text"}[a.click_by]
                by = "-android uiautomator"
                value = "new UiSelector()." + method + "(" + json.dumps(a.value,ensure_ascii=False) + ").className(" + json.dumps(a.class_name) + ")"
            nodes = driver.find_elements(by, value)
            if len(nodes) != 1:
                action_error = "locator_match_count:" + str(len(nodes))
            elif a.text is not None:
                try:
                    fill_unique_edit_text(driver,nodes[0],a.text)
                    if a.submit_search:
                        driver.execute_script("mobile: performEditorAction",{"action":"search"})
                except RuntimeError as ex:
                    action_error=str(ex)
                except Exception as ex:
                    action_error=type(ex).__name__
            else:
                if a.gesture_click:
                    driver.execute_script("mobile: clickGesture", {"elementId":nodes[0].id})
                else:
                    nodes[0].click()
            if not action_error:
                time.sleep(4)
        elif a.back:
            driver.back()
            time.sleep(4)
        elif a.scroll_by:
            containers=driver.find_elements(a.scroll_by,a.scroll_value)
            if len(containers)!=1:
                action_error="scroll_container_match_count:"+str(len(containers))
            elif str(containers[0].get_attribute("scrollable")).lower()!="true":
                action_error="container_is_not_scrollable"
            else:
                can_scroll_more=driver.execute_script("mobile: scrollGesture",
                    {"elementId":containers[0].id,"direction":a.direction,"percent":0.7})
                time.sleep(4)
        xml = driver.page_source
        reason = block_reason(xml)
        folder = Path(__file__).resolve().parents[1] / "data" / "captures"
        folder.mkdir(parents=True, exist_ok=True)
        evidence = folder / (uuid4().hex + ".xml")
        evidence.write_bytes(xml.encode("utf-8"))
        if not driver.save_screenshot(str(evidence.with_suffix(".png"))):
            raise RuntimeError("capture_screenshot_failed")
        version = command(["adb", "-s", udid, "shell", "dumpsys", "package", a.package])["output"]
        matched = re.search(r"versionName=(\S+)", version)
        metadata = {"source": "live_ui", "channel": a.channel, "stage": a.stage,
                    "channel_verified": False, "observed_at": now(), "device_id": udid,
                    "action": {"click_by": a.click_by, "locator": a.value,
                               "gesture_click": a.gesture_click,
                               "input_changed": a.text is not None, "back": a.back,
                               "scroll_by": a.scroll_by, "scroll_locator": a.scroll_value,
                               "direction": a.direction if a.scroll_by else None},
                    "action_error": action_error, "expected_package": a.package,
                    "can_scroll_more": can_scroll_more,
                    "package": driver.current_package, "activity": driver.current_activity,
                    "app_version": matched.group(1) if matched else None,
                    "blocked": bool(reason), "reason": reason,
                    "sha256": hashlib.sha256(xml.encode()).hexdigest(),
                    "screenshot_sha256": hashlib.sha256(evidence.with_suffix(".png").read_bytes()).hexdigest(),
                    "notice": "Local pilot evidence, channel semantics require review"}
        evidence.with_suffix(".json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
        if reason:
            mark_blocked(udid, reason, evidence.stem)
        print(json.dumps({"evidence": str(evidence), "stage": a.stage, "blocked": bool(reason),
                          "reason": reason, "action_error": action_error,
                          "text_nodes": len(parse_xml_text(xml))}, ensure_ascii=False))
        if action_error:
            sys.exit(2)
    finally:
        driver.quit()

