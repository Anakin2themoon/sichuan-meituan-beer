"""Real Appium transport smoke check; explicitly not Meituan collection evidence."""
from pathlib import Path
from datetime import datetime, timezone, timedelta
import json
import os
from appium import webdriver
from appium.options.android import UiAutomator2Options

opts = UiAutomator2Options()
opts.platform_name = "Android"
opts.automation_name = "UiAutomator2"
opts.udid = os.environ["ANDROID_UDID"]
opts.no_reset = True
opts.new_command_timeout = 90
folder = Path(__file__).resolve().parents[1] / "data" / "device_smoke" / datetime.now().strftime("%Y%m%d_%H%M%S")
folder.mkdir(parents=True, exist_ok=True)
driver = webdriver.Remote(os.getenv("APPIUM_URL", "http://127.0.0.1:4723"), options=opts)
try:
    xml = driver.page_source
    (folder / "page.xml").write_bytes(xml.encode("utf-8"))
    driver.save_screenshot(str(folder / "screen.png"))
    result = {"source": "device_smoke", "meituan_verified": False,
              "time": datetime.now(timezone(timedelta(hours=8))).isoformat(), "udid": opts.udid,
              "session_created": True, "xml_bytes": len(xml.encode()),
              "package": driver.current_package, "activity": driver.current_activity,
              "platformVersion": driver.capabilities.get("platformVersion"),
              "evidence_dir": str(folder)}
    (folder / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))
finally:
    driver.quit()

