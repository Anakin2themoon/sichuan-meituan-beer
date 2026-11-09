from contextlib import nullcontext
import time
import pytest
import xml.etree.ElementTree as ET
from appium import webdriver
from test_flash_shops_menu import chain
from test_food_live import make_capture
from test_retail_observations import header
from beer_system.flash_shops import record_shop_results
from beer_system.flash_store_menu import bind_store_entry,collect_store_pages
from beer_system.store import rows


@pytest.mark.parametrize('remaining',[None,100])
def test_each_visible_category_is_visited_without_claiming_selection_or_end(tmp_path,monkeypatch,remaining):
    import beer_system.live_address as live
    import beer_system.device_lock as locks
    import beer_system.device_gate as gates
    import beer_system.diagnostics as diagnostics
    b,search,entry=chain(tmp_path,monkeypatch)
    record_shop_results(b['city_context_id'],search,'酒行')
    session=bind_store_entry(rows('SELECT id FROM flash_shop_discoveries')[0]['id'],entry)
    actions=[]
    class Driver:
        closed=False
        def update_settings(self,*a):pass
        def quit(self):self.closed=True
        def execute_script(self,*a):raise AssertionError('One page per category must not scroll products')
    driver=Driver()
    class UI:
        def __init__(self,*a,**kw):self.current='初始';self.counter=0
        def snapshot(self,stage):
            self.counter+=1
            root=ET.fromstring(header().replace('示例酒铺（非真实）','酒小二（单元测试店）'))
            root.set('bounds','[0,0][1080,2208]')
            side=ET.SubElement(root,'node',{'class':'android.widget.ScrollView','scrollable':'true','bounds':'[0,400][230,2000]'})
            for label in ('示例白酒','示例啤酒'):
                y=500 if label=='示例白酒' else 650
                ET.SubElement(side,'node',{'class':'android.widget.TextView','text':label,'bounds':f'[30,{y}][180,{y+50}]'})
            listing=ET.SubElement(root,'node',{'class':'androidx.recyclerview.widget.RecyclerView'})
            card=ET.SubElement(listing,'node',{'class':'android.widget.FrameLayout'})
            for text in (self.current+'商品330ml','¥8','¥10'):
                ET.SubElement(card,'node',{'class':'android.widget.TextView','text':text})
            xml=ET.tostring(root,encoding='unicode')
            self.last_path=make_capture(tmp_path,monkeypatch,'traversal'+str(self.counter),xml,stage,
                'com.meituan.msc.modules.container.MSCActivity','2026-11-06T12:06:00+08:00',channel='flash')
            return xml,{'activity':'com.meituan.msc.modules.container.MSCActivity'}
        def mutate(self,by,selector,stage,activity):
            self.current=next(label for label in ('示例白酒','示例啤酒') if '"'+label+'"' in selector)
            actions.append(self.current)
            return self.snapshot(stage)
    monkeypatch.setenv('ANDROID_UDID','synthetic-test-device')
    monkeypatch.setattr(live,'FoodNativeAddressUI',UI)
    monkeypatch.setattr(locks,'device_lock',lambda *a:nullcontext())
    monkeypatch.setattr(gates,'assert_device_allowed',lambda *a:None)
    monkeypatch.setattr(diagnostics,'command',lambda *a:{'output':'versionName=12.68.402'})
    monkeypatch.setattr(webdriver,'Remote',lambda *a,**kw:driver)
    monkeypatch.setattr(time,'sleep',lambda *a:None)
    if remaining is not None:
        monkeypatch.setattr('beer_system.flash_store_menu.context_remaining_seconds',lambda *a:remaining)
    result=collect_store_pages(session['session_id'],page_limit=2,traverse_categories=True,pages_per_category=1)
    assert result['status']=='partial' and driver.closed
    if remaining is not None:
        assert result['pages']==1 and result['refresh_required']
        assert result['reason']=='fresh_context_refresh_required' and actions==[]
        assert result['evidence_ids'] and not result['all_variants_verified']
        return
    assert result['pages']==2
    assert actions==['示例白酒','示例啤酒']
    assert all(v['pages']==1 and not v['end_verified'] for v in result['category_visits'])
    assert not result['all_categories_verified'] and not result['all_variants_verified']
    assert not result['category_selection_verified']
    assert all(p['category_raw'] is None for p in rows('SELECT * FROM flash_store_products'))
    assert {p['pages_read'] for p in rows('SELECT * FROM flash_store_categories')}=={1}


def test_context_budget_uses_older_proof_without_extending_either_window():
    from beer_system.flash_store_menu import context_remaining_seconds
    assert context_remaining_seconds('2026-11-08T05:13:00+08:00','2026-11-08T05:05:00+08:00',
                                     '2026-11-08T05:00:00+08:00')==120
    assert context_remaining_seconds('2026-11-08T05:16:00+08:00','2026-11-08T05:05:00+08:00',
                                     '2026-11-08T05:00:00+08:00')==-60


def test_sidebar_labels_under_checkout_or_without_rect_are_not_navigation_targets():
    from beer_system.flash_store_menu import sidebar_categories,navigable_sidebar_categories
    root=ET.Element('hierarchy',{'bounds':'[0,0][1080,2208]'})
    side=ET.SubElement(root,'node',{'class':'android.widget.ScrollView','scrollable':'true','bounds':'[0,400][230,2208]'})
    for text,bounds in [('可见分类','[30,500][180,550]'),('被底栏覆盖','[30,1850][180,1900]'),('无有效位置','[0,0][0,0]')]:
        ET.SubElement(side,'node',{'class':'android.widget.TextView','text':text,'bounds':bounds})
    ET.SubElement(root,'node',{'class':'android.view.ViewGroup','bounds':'[0,1800][1080,2208]'})
    xml=ET.tostring(root,encoding='unicode')
    assert len(sidebar_categories(xml))==3
    assert navigable_sidebar_categories(xml)==['可见分类']


def test_nested_horizontal_filters_and_tiny_lists_are_not_products_or_scroll_targets():
    from beer_system.flash_store_menu import product_menu_scope,parse_store_cards
    root=ET.Element('hierarchy',{'bounds':'[0,0][1080,2340]'})
    ET.SubElement(root,'node',{'class':'android.widget.ScrollView','scrollable':'true','bounds':'[0,400][230,2208]'})
    listing=ET.SubElement(root,'node',{'class':'androidx.recyclerview.widget.RecyclerView','scrollable':'true','bounds':'[230,400][1080,2208]'})
    filters=ET.SubElement(listing,'node',{'class':'androidx.recyclerview.widget.RecyclerView','scrollable':'true','bounds':'[253,403][983,500]'})
    option=ET.SubElement(filters,'node',{'class':'android.widget.FrameLayout'})
    for text in ('按销量','按价格'):ET.SubElement(option,'node',{'class':'android.widget.TextView','text':text})
    ET.SubElement(listing,'node',{'class':'androidx.recyclerview.widget.RecyclerView','scrollable':'false','bounds':'[230,400][1080,401]'})
    card=ET.SubElement(listing,'node',{'class':'android.widget.FrameLayout'})
    for text in ('示例啤酒500ml','¥8','¥10'):ET.SubElement(card,'node',{'class':'android.widget.TextView','text':text})
    xml=ET.tostring(root,encoding='unicode')
    assert product_menu_scope(xml).get('bounds')=='[230,400][1080,2208]'
    assert [p['product_name_raw'] for p in parse_store_cards(xml)]==['示例啤酒500ml']
    listing.set('bounds','[230,400][1080,1100]')
    ET.SubElement(root,'node',{'class':'androidx.recyclerview.widget.RecyclerView','bounds':'[230,1200][1080,2208]'})
    xml=ET.tostring(root,encoding='unicode')
    assert product_menu_scope(xml) is None and parse_store_cards(xml)==[]
