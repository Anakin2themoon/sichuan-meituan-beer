from contextlib import nullcontext
from pathlib import Path
import pytest
from beer_system.settings import ROOT
from beer_system.detail_item_ui import MENU


@pytest.mark.parametrize('restore_matches',[True,False])
def test_full_header_check_must_restore_last_discovered_viewport(monkeypatch,restore_matches):
    import beer_system.detail_menu as module
    ids=['453f8ba9ac4b443d9313dc9b2390affb','395b4d140ea44781bf73226322953d06',
         'e8cbb4fb889d402e96f57d290ec419bb']
    paths=[ROOT/'data/captures'/(id+'.xml') for id in ids]
    if not all(p.exists() for p in paths):pytest.skip('local menu evidence not packaged')
    collapsed,expanded,recovered=[p.read_text(encoding='utf-8') for p in paths]
    assert '麒麟' not in expanded and '麒麟' in collapsed
    gestures=[]
    class Driver:
        def update_settings(self,*a):pass
        def execute_script(self,method,args):gestures.append((method,args));return False
        def quit(self):pass
    class UI:
        def __init__(self,*a,**k):self.last_path=paths[0]
        def snapshot(self,stage):
            if stage=='region_details_menu_preflight':return collapsed,{'activity':MENU}
            self.last_path=paths[2]
            return (recovered if restore_matches else expanded),{'activity':MENU}
    def header(driver,ui,*args):
        ui.last_path=paths[1];return expanded,{'activity':MENU}
    monkeypatch.setenv('ANDROID_UDID','test')
    monkeypatch.setattr(module,'device_lock',lambda d:nullcontext())
    monkeypatch.setattr(module,'assert_device_allowed',lambda d:None)
    monkeypatch.setattr(module.webdriver,'Remote',lambda *a,**k:Driver())
    monkeypatch.setattr(module,'FoodNativeAddressUI',UI)
    monkeypatch.setattr(module,'restore_full_menu_header',header)
    monkeypatch.setattr(module.time,'sleep',lambda s:None)
    store='酒时送·啤酒·红酒.洋酒（天府广场店）'
    if not restore_matches:
        with pytest.raises(ValueError,match='restore_signature_mismatch'):module.navigate_menu(store)
    else:
        result=module.navigate_menu(store)
        assert any('麒麟' in name for name in result['signature'])
        assert result['full_store_identity_evidence_id']==ids[1]
        assert result['can_scroll_more'] is None  # restoration cannot prove end
    assert len(gestures)==1
