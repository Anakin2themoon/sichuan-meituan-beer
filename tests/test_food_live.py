"""Synthetic evidence contracts; all writes stay in pytest's isolated database."""
import hashlib
import json
import xml.etree.ElementTree as ET
from pathlib import Path
import pytest
import beer_system.evidence as evidence
from beer_system.food_live import profile,parse_food_shop_cards,confirm_food_location,register_food_directory
from beer_system.store import add_location,rows
from beer_system.sampling import seed_sampling_plan


def test_observed_alternate_food_icon_still_requires_exact_channel_description():
    from beer_system.food_live import food_channel_visible
    cfg=profile();r=ET.Element('hierarchy')
    n=ET.SubElement(r,'android.widget.ImageView',{'resource-id':'com.sankuai.meituan:id/waimai_channel_icon','content-desc':'外卖'})
    assert food_channel_visible(r,cfg)
    n.set('content-desc','闪购');assert not food_channel_visible(r,cfg)
    n.set('content-desc','外卖');n.set('resource-id','unknown');assert not food_channel_visible(r,cfg)


def card(name="示例餐厅（非真实）",sales="月售100+",delivery="免配送费"):
    cfg=profile()
    node=ET.Element(cfg["card_class"],{"clickable":"true"})
    for value in (name,sales,delivery):
        ET.SubElement(node,cfg["leaf_class"],{"text":value})
    return ET.tostring(node,encoding="unicode")


def make_capture(tmp_path,monkeypatch,name,xml,stage,activity,observed,channel="food"):
    monkeypatch.setattr(evidence,"ROOT",tmp_path)
    folder=tmp_path/"data"/"captures"; folder.mkdir(parents=True,exist_ok=True)
    path=folder/(name+".xml"); raw=xml.encode(); path.write_bytes(raw)
    path.with_suffix(".png").write_bytes(b"\x89PNG\r\n\x1a\nsynthetic-contract")
    cfg=profile()
    metadata={"source":"live_ui","channel":channel,"stage":stage,"activity":activity,
              "package":cfg["package_name"],"app_version":cfg["app_version"],
              "device_id":"synthetic-test-device","observed_at":observed,"blocked":False,
              "sha256":hashlib.sha256(raw).hexdigest()}
    path.with_suffix(".json").write_text(json.dumps(metadata),encoding="utf-8")
    return path


def chain(tmp_path,monkeypatch,distance=False):
    seed_sampling_plan()
    cfg=profile(); label="示例公共地点（非真实）"; address="成都市锦江区示例路1号（非真实）"
    location=add_location(label,city_code="510100",district_code="510104",address=address,origin="live_ui")
    target=rows("SELECT id FROM sampling_targets WHERE district_code=? AND slot=?",("510104","commercial"))[0]["id"]
    poi_root=ET.Element("hierarchy")
    ET.SubElement(poi_root,"android.view.View",{"text":"成都市"})
    row=ET.SubElement(poi_root,"android.view.View")
    ET.SubElement(row,"android.view.View",{"text":label})
    ET.SubElement(row,"android.view.View",{"text":('距您4.8km | ' if distance else '')+"四川省"+address})
    poi=make_capture(tmp_path,monkeypatch,"poi",ET.tostring(poi_root,encoding="unicode"),
                     cfg["poi_stage"],cfg["poi_activity"],"2026-11-06T12:00:00+08:00")
    root=ET.Element("hierarchy")
    ET.SubElement(root,"android.widget.TextView",{"resource-id":cfg["address_id"],"text":label+cfg["address_suffix"]})
    ET.SubElement(root,"android.widget.ImageView",{"resource-id":cfg["channel_icon_id"],"content-desc":cfg["channel_icon_description"]})
    root.append(ET.fromstring(card()))
    home=make_capture(tmp_path,monkeypatch,"home",ET.tostring(root,encoding="unicode"),
                      cfg["home_stage"],cfg["home_activity"],"2026-11-06T12:01:00+08:00")
    return home,poi,location,target


def test_nested_sales_badge_does_not_become_a_shop():
    xml="<hierarchy>"+card()+"</hierarchy>"
    parsed=parse_food_shop_cards(xml)
    assert len(parsed)==1 and parsed[0]["name"]=="示例餐厅（非真实）"
    assert parsed[0]["sales_raw"]=="月售100+"


def test_truncated_names_are_recorded_as_partial():
    parsed=parse_food_shop_cards("<hierarchy>"+card("示例餐厅（未完整")+"</hierarchy>")
    assert parsed[0]["name_status"]=="partial_visible_name"


@pytest.mark.parametrize('distance',[False,True])
def test_confirm_requires_same_row_poi_and_channel_readback(tmp_path,monkeypatch,distance):
    home,poi,location,target=chain(tmp_path,monkeypatch,distance)
    result=confirm_food_location(home,poi,location,target)
    assert result["address_confirmed"] and result["channel"]=="food"
    assert rows("SELECT status FROM sampling_runs WHERE target_id=? AND channel='food'",(target,))[0]["status"]=="address_confirmed"
    assert rows("SELECT status FROM sampling_runs WHERE target_id=? AND channel='flash'",(target,))[0]["status"]=="planned"


def test_discovery_is_idempotent_and_sales_have_shop_scope(tmp_path,monkeypatch):
    home,poi,location,target=chain(tmp_path,monkeypatch)
    confirmation=confirm_food_location(home,poi,location,target)["confirmation_id"]
    register_food_directory(home,confirmation)
    register_food_directory(home,confirmation)
    assert rows("SELECT count(*) n FROM shops WHERE origin='live_ui'")[0]["n"]==1
    sale=rows("SELECT * FROM sales WHERE origin='live_ui'")[0]
    assert sale["scope"]=="shop" and sale["sku_id"] is None
    assert sale["lower_bound"]==100 and sale["exact_value"] is None
    assert rows("SELECT count(*) n FROM prices")[0]["n"]==0


def test_order_page_never_enters_shop_registry(tmp_path,monkeypatch):
    home,poi,location,target=chain(tmp_path,monkeypatch)
    confirmation=confirm_food_location(home,poi,location,target)["confirmation_id"]
    metadata=json.loads(home.with_suffix(".json").read_text(encoding="utf-8"))
    metadata["stage"]="orders";metadata["activity"]="unverified.order.activity"
    home.with_suffix(".json").write_text(json.dumps(metadata),encoding="utf-8")
    with pytest.raises(ValueError,match="not_a_verified_food_directory"):
        register_food_directory(home,confirmation)


def test_wrong_channel_cannot_confirm_address(tmp_path,monkeypatch):
    home,poi,location,target=chain(tmp_path,monkeypatch)
    metadata=json.loads(home.with_suffix(".json").read_text(encoding="utf-8")); metadata["channel"]="flash"
    home.with_suffix(".json").write_text(json.dumps(metadata),encoding="utf-8")
    with pytest.raises(ValueError,match="context_unverified"):
        confirm_food_location(home,poi,location,target)


def test_wrong_area_cannot_confirm_address(tmp_path,monkeypatch):
    home,poi,location,target=chain(tmp_path,monkeypatch)
    other=rows("SELECT id FROM sampling_targets WHERE district_code=? AND slot=?",("510105","commercial"))[0]["id"]
    with pytest.raises(ValueError,match="area_mismatch"):
        confirm_food_location(home,poi,location,other)


@pytest.mark.parametrize('city_label,accepted',[('成都',True),('北京',False),('成都府',False)])
def test_only_observed_alias_for_same_city_is_accepted(tmp_path,monkeypatch,city_label,accepted):
    home,poi,location,target=chain(tmp_path,monkeypatch)
    raw=poi.read_text(encoding='utf-8').replace('text="成都市"','text="'+city_label+'"').encode()
    poi.write_bytes(raw)
    metadata=json.loads(poi.with_suffix('.json').read_text(encoding='utf-8'))
    metadata['sha256']=hashlib.sha256(raw).hexdigest()
    poi.with_suffix('.json').write_text(json.dumps(metadata),encoding='utf-8')
    if accepted:
        assert confirm_food_location(home,poi,location,target)['address_confirmed']
    else:
        with pytest.raises(ValueError,match='city_not_confirmed'):
            confirm_food_location(home,poi,location,target)


def test_partial_visit_does_not_inflate_completed_menu_metric(tmp_path,monkeypatch):
    from beer_system.store import connect
    from fastapi.testclient import TestClient
    from beer_system.app import app
    home,poi,location,target=chain(tmp_path,monkeypatch)
    confirmation=confirm_food_location(home,poi,location,target)["confirmation_id"]
    shop=register_food_directory(home,confirmation)["shop_ids"][0]
    with connect() as db:
        db.execute("INSERT INTO shop_visits(id,shop_id,location_id,menu_status) VALUES(?,?,?,'partial_unverified_end')",("test-partial",shop,location))
    stats=TestClient(app).get("/api/v1/dashboard?include_demo=false").json()["data"]
    assert stats["shops_visited"]==1 and stats["shops_checked"]==0


def test_menu_rejects_shop_from_another_sampling_location(tmp_path,monkeypatch):
    from beer_system.menu_observations import menu_profile,record_menu_observations
    from beer_system.store import connect
    home,poi,location,target=chain(tmp_path,monkeypatch)
    confirmation=confirm_food_location(home,poi,location,target)['confirmation_id']
    shop=register_food_directory(home,confirmation)['shop_ids'][0]
    cfg=menu_profile()
    xml='<hierarchy><android.widget.TextView text="示例餐厅（非真实）"/></hierarchy>'
    context=make_capture(tmp_path,monkeypatch,'menu-context',xml,cfg['context_stage'],cfg['menu_activity'],'2026-11-06T12:02:00+08:00')
    page=make_capture(tmp_path,monkeypatch,'menu-page',xml,cfg['page_stages'][0],cfg['menu_activity'],'2026-11-06T12:03:00+08:00')
    with connect() as db:db.execute('DELETE FROM discoveries WHERE shop_id=?',(shop,))
    with pytest.raises(ValueError,match='not_discovered_at_confirmed_location'):
        record_menu_observations(page,context,shop,confirmation,navigation_reviewed=True)
    assert rows('SELECT count(*) n FROM shop_visits')[0]['n']==0


def directory_pilot(tmp_path,monkeypatch,*,wrong_address=False,challenge=False):
    import beer_system.live_address as live
    import beer_system.live_food_discovery as discovery
    import beer_system.device_gate as gate
    home,poi,location,target=chain(tmp_path,monkeypatch)
    confirmation=confirm_food_location(home,poi,location,target)['confirmation_id']
    monkeypatch.setattr(live,'ROOT',tmp_path);monkeypatch.setattr(gate,'ROOT',tmp_path)
    monkeypatch.setattr(live,'now',lambda:'2026-11-06T12:02:00+08:00')
    monkeypatch.setattr(discovery.time,'sleep',lambda seconds:None)
    cfg=profile();pages=[]
    for suffix in ['甲','乙']:
        root=ET.Element('hierarchy')
        ET.SubElement(root,'android.widget.TextView',{'resource-id':cfg['address_id'],'text':('另一个公共地点（非真实）' if wrong_address else '示例公共地点（非真实）')+cfg['address_suffix']})
        outer=ET.SubElement(root,'androidx.recyclerview.widget.RecyclerView',{'resource-id':cfg['directory_scroll_id']})
        listing=ET.SubElement(outer,'androidx.recyclerview.widget.RecyclerView',{'resource-id':cfg['directory_card_list_id']})
        listing.append(ET.fromstring(card('示例餐厅'+suffix+'（非真实）')))
        pages.append(ET.tostring(root,encoding='unicode'))
    if challenge:pages[1]='<node text="身份核实"/>'
    class Container:
        id='synthetic-scroll-container'
        def get_attribute(self,key):return 'true'
    class Driver:
        current_package=cfg['package_name'];current_activity=cfg['home_activity'];index=0;scrolls=0
        @property
        def page_source(self):return pages[self.index]
        def save_screenshot(self,path):
            from pathlib import Path
            Path(path).write_bytes(b'\x89PNG\r\n\x1a\nsynthetic');return True
        def find_elements(self,*args):return [Container()]
        def execute_script(self,*args):self.index+=1;self.scrolls+=1;return False
    driver=Driver();ui=live.FoodNativeAddressUI(driver,'synthetic-test-device',cfg['app_version'])
    return discovery.ObservedFoodShopDiscoverer(ui,confirmation,3),driver


def test_directory_paging_registers_final_page_without_claiming_complete(tmp_path,monkeypatch):
    pilot,driver=directory_pilot(tmp_path,monkeypatch)
    report=pilot.discover()
    assert report['pages']==2 and report['distinct_local_shop_records']==2
    assert driver.scrolls==1 and report['status']=='partial_unverified_end'
    assert report['reason']=='observed_container_end_only' and not report['menu_tasks_queued']
    assert rows('SELECT count(*) n FROM prices')[0]['n']==0


def test_directory_wrong_current_address_stops_before_ingestion_or_scroll(tmp_path,monkeypatch):
    from beer_system.location_navigation import NavigationStop
    pilot,driver=directory_pilot(tmp_path,monkeypatch,wrong_address=True)
    with pytest.raises(NavigationStop,match='current_address_mismatch'):pilot.discover()
    assert driver.scrolls==0 and rows('SELECT count(*) n FROM shops')[0]['n']==0


def test_directory_challenge_after_one_page_stops_device_without_second_scroll(tmp_path,monkeypatch):
    from beer_system.location_navigation import NavigationStop
    from beer_system.device_gate import assert_device_allowed
    pilot,driver=directory_pilot(tmp_path,monkeypatch,challenge=True)
    with pytest.raises(NavigationStop,match='身份核实'):pilot.discover()
    assert driver.scrolls==1
    with pytest.raises(RuntimeError,match='device_blocked'):assert_device_allowed('synthetic-test-device')

