"""Safety and public-overlay boundaries for the native address adapter."""
import xml.etree.ElementTree as ET
import pytest
import beer_system.live_address as live
import beer_system.device_gate as gate
from beer_system.food_live import profile
from beer_system.location_navigation import AddressTarget,NavigationStop
from beer_system.native_poi import parse_native_candidates


def overlay(private=False,duplicate_input=False):
    root=ET.Element('hierarchy')
    if private:
        background=ET.SubElement(root,'android.view.View')
        ET.SubElement(background,'android.widget.TextView',{'text':'我的收货地址'})
        row=ET.SubElement(background,'android.view.View')
        ET.SubElement(row,'android.view.View',{'text':'示例私人地址（非真实）'})
        ET.SubElement(row,'android.view.View',{'text':'成都市锦江区示例私人路1号（非真实）'})
    scope=ET.SubElement(root,'android.widget.FrameLayout')
    ET.SubElement(scope,'android.widget.EditText',{'text':'示例公共地标（非真实）'})
    if duplicate_input:ET.SubElement(scope,'android.widget.EditText')
    ET.SubElement(scope,'android.view.View',{'text':'成都市'})
    row=ET.SubElement(scope,'android.view.View')
    ET.SubElement(row,'android.view.View',{'text':'示例公共地标（非真实）'})
    ET.SubElement(row,'android.view.View',{'text':'成都市锦江区示例公共路1号（非真实）'})
    return root


def test_displayed_saved_address_underlay_is_never_a_public_candidate():
    root=overlay(private=True);scope=live.public_search_scope(root,profile())
    assert '我的收货地址' not in [n.get('text') for n in scope.iter()]
    districts=[{'city_name':'成都市','city_code':'510100','district_name':'锦江区','district_code':'510104'}]
    result=parse_native_candidates(ET.tostring(scope,encoding='unicode'),districts,
                                   {'row_class':'android.view.View','text_class':'android.view.View'})
    assert len(result)==1 and result[0].label=='示例公共地标（非真实）'


def test_ambiguous_focused_inputs_refuse_scope():
    assert live.public_search_scope(overlay(duplicate_input=True),profile()) is None


def test_city_switch_is_anchored_to_search_overlay_not_saved_address_underlay():
    cfg=profile();root=overlay(private=True)
    ET.SubElement(root[0],'node',{'class':cfg['city_class'],'text':'成都市'})
    scope=root[1];scope.set('class','android.widget.FrameLayout');scope.set('bounds','[0,0][1080,2208]')
    selector=live.public_city_entry_selector(root,cfg,'成都市')
    assert cfg['input_class'] in selector and '[0,0][1080,2208]' in selector
    assert selector.endswith('[@text="成都市"]')
    assert sum(n.get('text')=='成都市' for n in root.iter())==2


def test_blurred_duplicate_placeholders_require_city_in_public_layer():
    root=overlay(private=True)
    background=root[0]
    ET.SubElement(background,'android.widget.TextView',{'resource-id':'address_input','text':'搜索您的收货地址'})
    scope=root[1];scope.remove(scope[0])
    ET.SubElement(scope,'android.widget.TextView',{'resource-id':'address_input','text':'搜索您的收货地址'})
    actual=live.public_search_scope(root,profile())
    assert actual is scope and '我的收货地址' not in [n.get('text') for n in actual.iter()]


class Driver:
    def __init__(self,xml):
        self.page_source=xml;self.current_package=profile()['package_name'];self.current_activity=profile()['poi_activity']
        self.actions=[]
    def save_screenshot(self,path):
        from pathlib import Path
        Path(path).write_bytes(b'\x89PNG\r\n\x1a\nsynthetic')
        return True
    def find_elements(self,*args):
        self.actions.append(args)
        return []


def test_known_coupon_overlay_is_closed_before_opening_public_address(monkeypatch):
    cfg=profile();ui=live.FoodNativeAddressUI(Driver(''),'test-device',cfg['app_version'])
    xml='<hierarchy><android.widget.TextView text="外卖大额神券"/><android.widget.TextView text="全部收下"/></hierarchy>'
    home={'activity':cfg['home_activity']};calls=[]
    monkeypatch.setattr(ui,'snapshot',lambda *a:(xml,home))
    def mutate(by,value,stage,activity):
        calls.append((by,value,stage))
        if stage=='food_coupon_overlay_closed':return '<hierarchy/>',home
        return ET.tostring(overlay(),encoding='unicode'),{'activity':cfg['poi_activity']}
    monkeypatch.setattr(ui,'mutate',mutate)
    ui.open_picker()
    assert calls[0][2]=='food_coupon_overlay_closed' and cfg['coupon_close_bounds'] in calls[0][1]
    assert calls[1][2]=='food_native_address_picker'


def test_challenge_is_saved_and_persistently_stops_before_any_action(tmp_path,monkeypatch):
    monkeypatch.setattr(live,'ROOT',tmp_path);monkeypatch.setattr(gate,'ROOT',tmp_path)
    driver=Driver('<node text="身份核实"/>')
    ui=live.FoodNativeAddressUI(driver,'synthetic-device',profile()['app_version'])
    with pytest.raises(NavigationStop) as stopped:ui.capture()
    assert stopped.value.status=='blocked'
    with pytest.raises(RuntimeError,match='device_blocked'):gate.assert_device_allowed('synthetic-device')
    assert driver.actions==[] and len(list((tmp_path/'data'/'captures').glob('*.xml')))==1


def test_unknown_version_never_starts_navigation():
    with pytest.raises(NavigationStop,match='unobserved_app_version'):
        live.FoodNativeAddressUI(Driver('<hierarchy/>'),'synthetic-device','unknown')


def test_mismatched_city_name_code_is_not_selected():
    driver=Driver('<hierarchy/>');ui=live.FoodNativeAddressUI(driver,'synthetic-device',profile()['app_version'])
    with pytest.raises(NavigationStop,match='city_code_or_scope_unverified'):
        ui.select_city('510300','成都市')
    assert driver.actions==[]


def test_food_adapter_cannot_be_used_for_flash():
    target=AddressTarget('510100','成都市','510104','锦江区','示例公共地点（非真实）','flash')
    with pytest.raises(ValueError,match='does_not_support_flash'):live.run_food_address(target)
