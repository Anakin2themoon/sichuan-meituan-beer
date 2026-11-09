"""Optional Android UI probe. No private endpoints, signatures, or access-control bypass."""
import hashlib
import json
import os
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from uuid import uuid4
from .settings import ROOT
from .store import connect, now
from .device_lock import device_lock
from .diagnostics import doctor, command, parse_devices
from .device_gate import assert_device_allowed, mark_blocked

BLOCK_WORDS = ["验证码", "安全验证", "账号异常", "访问受限", "访问限制", "异常请求", "操作过于频繁", "拒绝访问", "账号限制", "身份验证", "身份核实", "滑块验证", "滑块校验"]

def parse_xml_text(xml: str) -> list[dict]:
    root=ET.fromstring(xml)
    found=[]
    for node in root.iter():
        text=node.attrib.get("text") or node.attrib.get("content-desc") or ""
        if text.strip():
            found.append({"text":text,"bounds":node.attrib.get("bounds", ""),
                          "resource_id":node.attrib.get("resource-id", ""),
                          "class":node.attrib.get("class", "")})
    return found

def block_reason(xml: str) -> str|None:
    if "H403##" in xml and ("云端数据错误" in xml or "联系客服" in xml):
        return "platform_access_error_H403"
    for s in BLOCK_WORDS:
        if s in xml:return s
    try:root=ET.fromstring(xml)
    except ET.ParseError:return None
    observed=json.loads((ROOT/'config/selectors/meituan_access_errors_observed.json').read_text(encoding='utf-8'))
    pending=[root]
    while pending:
        node=pending.pop()
        if node.get('displayed')=='false':continue
        if node.get('resource-id') in observed['error_view_ids']:
            value=re.sub(r'\s+','',node.get('text') or node.get('content-desc') or '')
            if value.startswith('(') and value.endswith(')'):value=value[1:-1]
            if any(re.fullmatch(re.escape(code)+r'(?:#.*)?',value) for code in observed['blocked_codes']):
                return 'platform_access_error_H403'
        pending.extend(node)
    return None

def capture_live(channel: str, udid: str | None=None, server_url:str|None=None) -> dict:
    if channel not in {"flash", "food"}:
        raise ValueError("Invalid channel")
    if not os.getenv(channel.upper()+"_PACKAGE"):
        raise RuntimeError("请先人工确认 App 的真实包名并配置 FLASH_PACKAGE/FOOD_PACKAGE")
    selected = resolve_udid(udid)
    with device_lock(selected):
        assert_device_allowed(selected)
        return _capture_live(channel, selected, server_url)


def resolve_udid(udid=None):
    selected = udid or os.getenv("ANDROID_UDID")
    result = command(["adb", "devices", "-l"])
    devices = parse_devices(result["output"]) if result["ok"] else []
    online = [d["udid"] for d in devices if d["state"] == "device" and d["emulator"]]
    if selected:
        if selected not in online:
            raise RuntimeError("configured_avd_not_online")
        return selected
    if len(online) != 1:
        raise RuntimeError("需要一个在线 AVD；多个实例时显式设置 ANDROID_UDID")
    return online[0]


def _capture_live(channel: str, udid: str, server_url:str|None=None) -> dict:
    if channel not in {"flash","food"}:raise ValueError("Invalid channel")
    package=os.getenv("FLASH_PACKAGE" if channel=="flash" else "FOOD_PACKAGE", "")
    if not package:
        raise RuntimeError("请先人工确认 App 的真实包名并配置 FLASH_PACKAGE/FOOD_PACKAGE")
    try:
        from appium import webdriver
        from appium.options.android import UiAutomator2Options
    except ImportError as exc:
        raise RuntimeError("缺少 Appium Python Client：pip install Appium-Python-Client") from exc
    opts=UiAutomator2Options()
    opts.platform_name="Android"
    opts.automation_name="UiAutomator2"
    opts.udid=udid
    opts.app_package=package
    activity=os.getenv(channel.upper()+"_ACTIVITY")
    if activity:
        opts.app_activity=activity
    opts.no_reset=True
    opts.new_command_timeout=90
    endpoint=server_url or os.getenv("APPIUM_URL") or "http://127.0.0.1:4723"
    driver=webdriver.Remote(endpoint,options=opts)
    try:
        xml=driver.page_source
        reason=block_reason(xml)
        if driver.current_package != package:
            reason=reason or "unexpected_package"
        out=ROOT/"data"/"captures";out.mkdir(parents=True,exist_ok=True)
        evidence_id=uuid4().hex
        x=out/(evidence_id+".xml");p=out/(evidence_id+".png")
        # WARNING: local evidence can contain screen personal data. Never upload it automatically.
        x.write_bytes(xml.encode("utf-8"))
        if not driver.save_screenshot(str(p)):
            raise RuntimeError("capture_screenshot_failed")
        version_output=command(["adb","-s",udid,"shell","dumpsys","package",package])["output"]
        import re
        version_match=re.search(r"versionName=(\S+)",version_output)
        metadata={"source":"live_ui","channel":channel,"device_id":udid,"observed_at":now(),
                  "sha256":hashlib.sha256(xml.encode()).hexdigest(),
                  "screenshot_sha256":hashlib.sha256(p.read_bytes()).hexdigest(),
                  "package":driver.current_package,"activity":driver.current_activity,
                  "app_version":version_match.group(1) if version_match else None,
                  "model":driver.capabilities.get("deviceModel"),
                  "android_version":driver.capabilities.get("platformVersion"),
                  "blocked":bool(reason),"reason":reason}
        x.with_suffix(".json").write_text(json.dumps(metadata,ensure_ascii=False,indent=2),encoding="utf-8")
        hash_=hashlib.sha256(xml.encode()).hexdigest()
        if reason:
            mark_blocked(udid, reason, evidence_id)
        with connect() as c:
            c.execute("INSERT INTO evidence(id,channel,device_id,created_at,xml_path,screenshot_path,sha256,block_reason,source) VALUES(?,?,?,?,?,?,?,?,?)",
              (evidence_id,channel,opts.udid,now(),str(x.relative_to(ROOT)),str(p.relative_to(ROOT)),hash_,reason,"live_ui"))
        return {"evidence_id":evidence_id,"text_nodes":len(parse_xml_text(xml)),"blocked":bool(reason),"reason":reason,
                "xml_file":str(x),"screenshot_file":str(p),"notice":"证据仅在本机；含可能的敏感信息，请人工清理后分享"}
    finally:
        driver.quit()
