"""Optional openatx read-only capture backend. No taps, launch, cart or checkout.

Explicitly selected, never an automatic fallback after platform restrictions.
Shares the Appium device lock, gate and evidence contract.
"""
import hashlib
import json
import os
import re
import urllib.request
import urllib.error
from uuid import uuid4
from .device_gate import assert_device_allowed,mark_blocked
from .device_lock import device_lock
from .diagnostics import command
from .probe import resolve_udid,block_reason,parse_xml_text
from .settings import ROOT
from .store import connect,now


def ensure_no_appium_session():
    endpoint=os.getenv('APPIUM_URL','http://127.0.0.1:4723').rstrip('/')+'/sessions'
    try:
        with urllib.request.urlopen(endpoint,timeout=3) as response:
            report=json.load(response)
    except urllib.error.HTTPError as ex:
        raise RuntimeError('appium_session_state_unknown') from ex
    except urllib.error.URLError as ex:
        if isinstance(ex.reason,ConnectionRefusedError):return
        raise RuntimeError('appium_session_state_unknown') from ex
    if not isinstance(report.get('value'),list):raise RuntimeError('appium_session_state_unknown')
    if report['value']:raise RuntimeError('active_appium_session_conflicts_with_u2')


def connect_device(udid):
    try:import uiautomator2
    except ImportError as ex:raise RuntimeError('install_requirements_u2_first') from ex
    return uiautomator2.connect(udid)


def capture_u2(channel,udid=None):
    if channel not in {'food','flash'}:raise ValueError('invalid_channel')
    package=os.getenv(channel.upper()+'_PACKAGE')
    if not package:raise ValueError('observed_package_configuration_required')
    selected=resolve_udid(udid)
    with device_lock(selected):
        assert_device_allowed(selected)
        ensure_no_appium_session()
        device=connect_device(selected)
        before=device.app_current()
        if before.get('package')!=package:raise RuntimeError('open_expected_app_manually_before_u2_capture')
        xml=device.dump_hierarchy(compressed=False)
        nodes=parse_xml_text(xml)
        reason=block_reason(xml)
        folder=ROOT/'data'/'captures';folder.mkdir(parents=True,exist_ok=True)
        path=folder/(uuid4().hex+'.xml');path.write_bytes(xml.encode('utf-8'))
        device.screenshot(str(path.with_suffix('.png')))
        png=path.with_suffix('.png').read_bytes()
        if not png.startswith(b'\x89PNG\r\n\x1a\n'):raise RuntimeError('invalid_u2_screenshot')
        after=device.app_current()
        context_changed=any(before.get(k)!=after.get(k) for k in ('package','activity'))
        output=command(['adb','-s',selected,'shell','dumpsys','package',package])['output']
        version=re.search(r'versionName=(\S+)',output)
        metadata={'source':'live_ui','backend':'uiautomator2','channel':channel,'channel_verified':False,
                  'stage':'u2_readonly_probe','device_id':selected,'package':before['package'],
                  'activity':before.get('activity'),'app_version':version.group(1) if version else None,
                  'observed_at':now(),'blocked':bool(reason),'reason':reason,
                  'action_error':'capture_context_changed' if context_changed else None,
                  'sha256':hashlib.sha256(xml.encode()).hexdigest(),'screenshot_sha256':hashlib.sha256(png).hexdigest()}
        path.with_suffix('.json').write_text(json.dumps(metadata,ensure_ascii=False,indent=2),encoding='utf-8')
        if reason:mark_blocked(selected,reason,path.stem)
        if context_changed:raise RuntimeError('capture_context_changed')
        if not version:raise RuntimeError('app_version_not_visible')
        with connect() as db:
            db.execute('INSERT INTO evidence(id,channel,device_id,created_at,xml_path,screenshot_path,sha256,block_reason,source) VALUES(?,?,?,?,?,?,?,?,?)',
                       (path.stem,channel,selected,metadata['observed_at'],path.relative_to(ROOT).as_posix(),path.with_suffix('.png').relative_to(ROOT).as_posix(),metadata['sha256'],reason,'live_ui'))
        return {'evidence_id':path.stem,'xml_file':str(path),'backend':'uiautomator2','blocked':bool(reason),
                'reason':reason,'text_nodes':len(nodes),'channel_verified':False,'qualified_prices_created':0}
