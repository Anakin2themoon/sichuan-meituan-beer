from pathlib import Path
import pytest
import beer_system.u2_probe as probe
import beer_system.device_gate as gate
import beer_system.evidence as evidence
from beer_system.store import rows


def environment(tmp_path,monkeypatch,xml='<hierarchy><node text="示例公共页面（非真实）"/></hierarchy>'):
    monkeypatch.setenv('FOOD_PACKAGE','synthetic.contract')
    monkeypatch.setattr(probe,'ROOT',tmp_path);monkeypatch.setattr(gate,'ROOT',tmp_path);monkeypatch.setattr(evidence,'ROOT',tmp_path)
    monkeypatch.setattr(probe,'resolve_udid',lambda udid:'synthetic-device')
    monkeypatch.setattr(probe,'ensure_no_appium_session',lambda:None)
    monkeypatch.setattr(probe,'command',lambda args:{'output':'versionName=synthetic-version'})
    class Device:
        package='synthetic.contract'
        def app_current(self):return {'package':self.package,'activity':'synthetic.activity'}
        def dump_hierarchy(self,**kwargs):return xml
        def screenshot(self,path):Path(path).write_bytes(b'\x89PNG\r\n\x1a\nsynthetic')
    d=Device();monkeypatch.setattr(probe,'connect_device',lambda udid:d)
    return d


def test_readonly_backend_uses_shared_evidence_and_never_creates_prices(tmp_path,monkeypatch):
    environment(tmp_path,monkeypatch)
    report=probe.capture_u2('food');_,metadata=evidence.read_capture(Path(report['xml_file']))
    assert metadata['backend']=='uiautomator2' and not metadata['channel_verified']
    assert rows('SELECT count(*) n FROM evidence')[0]['n']==1
    assert rows('SELECT count(*) n FROM prices')[0]['n']==0


def test_captcha_stops_both_backends_and_cannot_be_replayed(tmp_path,monkeypatch):
    environment(tmp_path,monkeypatch,'<node text="身份核实"/>')
    report=probe.capture_u2('food');assert report['blocked']
    with pytest.raises(ValueError,match='blocked_capture'):evidence.read_capture(Path(report['xml_file']))
    with pytest.raises(RuntimeError,match='device_blocked'):probe.capture_u2('food')


def test_wrong_foreground_app_is_not_launched_or_captured(tmp_path,monkeypatch):
    d=environment(tmp_path,monkeypatch);d.package='another.app'
    with pytest.raises(RuntimeError,match='open_expected_app'):probe.capture_u2('food')
    assert not list(tmp_path.rglob('*.xml'))


def test_active_appium_session_prevents_connecting_u2(tmp_path,monkeypatch):
    environment(tmp_path,monkeypatch)
    def conflict():raise RuntimeError('active_appium_session_conflicts_with_u2')
    monkeypatch.setattr(probe,'ensure_no_appium_session',conflict)
    monkeypatch.setattr(probe,'connect_device',lambda udid:pytest.fail('must not connect'))
    with pytest.raises(RuntimeError,match='active_appium_session'):probe.capture_u2('food')
