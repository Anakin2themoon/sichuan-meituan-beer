import beer_system.live_address as module


def test_non_popular_city_uses_letter_and_exact_full_city_label(monkeypatch):
    class Driver:
        def find_elements(self,by,value):
            return [object()] if 'android.widget.TextView' in value and '自贡市' in value else []
    ui=module.FoodNativeAddressUI(Driver(),'test-device','12.68.402')
    ui.city_label='成都市';calls=[]
    monkeypatch.setattr(ui,'mutate',lambda *a,**kw:calls.append(a))
    monkeypatch.setattr(ui,'snapshot',lambda *a:('<hierarchy/>',{}))
    ui.select_city('510300','自贡市')
    assert len(calls)==3
    assert '字母索引' in calls[1][1] and '"Z"' in calls[1][1]
    assert '自贡市' in calls[2][1] and 'android.widget.TextView' in calls[2][1]
    assert ui.cities['自贡']=='510300'


def test_alphabetical_scope_requires_foreground_city_marker_and_named_rows():
    import xml.etree.ElementTree as ET
    r=ET.Element('hierarchy')
    listing=ET.SubElement(r,'android.view.View',{'class':'android.view.View','scrollable':'true','bounds':'[0,269][1080,2209]'})
    for name in ('杂多县','赞皇县'):
        row=ET.SubElement(listing,'android.view.View',{'resource-id':name})
        ET.SubElement(row,'android.widget.TextView',{'class':'android.widget.TextView','text':name})
    assert module.alphabetical_city_scope(r) is None
    ET.SubElement(r,'android.view.View',{'text':'当前定位城市 成都'})
    assert module.alphabetical_city_scope(r) is listing
