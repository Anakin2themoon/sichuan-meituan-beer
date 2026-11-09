import csv
import xml.etree.ElementTree as ET
import pytest
from test_flash_alcohol import context
from test_food_live import make_capture
from test_retail_observations import header
from beer_system.flash_alcohol import bind_visible_chengdu
from beer_system.flash_shops import record_shop_results,SEARCH_ACTIVITY,RESULT_LIST,QUERY_ID,LOCATION_ID
from beer_system.flash_store_menu import bind_store_entry,record_store_page
from beer_system.liquor_catalogue import export_liquor_catalogue
from beer_system.store import rows


def chain(tmp_path,monkeypatch):
    label,main,flash=context(tmp_path,monkeypatch);b=bind_visible_chengdu(main,flash)
    r=ET.Element('hierarchy')
    for resource,text in ((QUERY_ID,'酒行'),(LOCATION_ID,label)):
        ET.SubElement(r,'android.widget.TextView',{'resource-id':resource,'text':text})
    listing=ET.SubElement(r,'androidx.recyclerview.widget.RecyclerView',{'resource-id':RESULT_LIST})
    card=ET.SubElement(listing,'android.widget.FrameLayout')
    name='酒小二（单元测试店）'
    for text in (name,'月售1000+','起送¥20','免配送费','30分钟'):
        ET.SubElement(card,'android.widget.TextView',{'text':text})
    search=make_capture(tmp_path,monkeypatch,'search',ET.tostring(r,encoding='unicode'),
        'flash_liquor_search_results_loaded',SEARCH_ACTIVITY,'2026-11-06T12:04:00+08:00',channel='flash')
    root=ET.fromstring(header().replace('示例酒铺（非真实）',name).replace('美团专送','商家自配'))
    products=ET.SubElement(root,'androidx.recyclerview.widget.RecyclerView')
    for product,amount,original in [('示例干红葡萄酒750ml','¥68','¥101'),('首瓶示例啤酒500ml','¥0.1','¥8')]:
        row=ET.SubElement(products,'android.widget.FrameLayout')
        for text in (product,'月售11',amount,original):ET.SubElement(row,'android.widget.TextView',{'text':text})
    entry=make_capture(tmp_path,monkeypatch,'store',ET.tostring(root,encoding='unicode'),
        'flash_liquor_store_entry','com.meituan.msc.modules.container.MSCActivity','2026-11-06T12:05:00+08:00',channel='flash')
    return b,search,entry


def test_discovery_and_exact_branch_menu_preserve_goods_but_quarantine_unexposed_badges(tmp_path,monkeypatch):
    b,search,entry=chain(tmp_path,monkeypatch)
    result=record_shop_results(b['city_context_id'],search,'酒行')
    assert result['specialist_candidates']==1 and not result['platform_shop_ids_exposed']
    d=rows('SELECT * FROM flash_shop_discoveries')[0]
    assert d['shop_sales_raw']=='月售1000+'
    s=bind_store_entry(d['id'],entry);record_store_page(s['session_id'],entry)
    records=rows('SELECT * FROM flash_store_products')
    assert len(records)==2 and all(p['sales_raw']=='月售11' for p in records)
    out=tmp_path/'export';report=export_liquor_catalogue(out)
    assert report['accepted_observations']==0 and report['rejected_observations']==2
    with (out/'all_observed_liquor_products.csv').open(encoding='utf-8-sig') as f:goods=list(csv.DictReader(f))
    assert len(goods)==2 and all(p['price']==p['price_raw']=='' for p in goods)
    assert {p['name'] for p in goods}=={'示例干红葡萄酒750ml','首瓶示例啤酒500ml'}
    assert all(p['store']=='酒小二（单元测试店）' and not p['sku_id'] for p in goods)
    with (out/'shop_menu_backlog.csv').open(encoding='utf-8-sig') as f:backlog=list(csv.DictReader(f))
    assert len(backlog)==1 and backlog[0]['status']=='partial'


def test_search_query_mismatch_does_not_create_discoveries(tmp_path,monkeypatch):
    b,search,entry=chain(tmp_path,monkeypatch)
    with pytest.raises(ValueError,match='location_or_query_mismatch'):
        record_shop_results(b['city_context_id'],search,'其他查询')
    assert not rows('SELECT * FROM flash_shop_discoveries')


@pytest.mark.parametrize('wrong_origin',[False,True])
def test_short_search_header_needs_full_origin_navigation_proof(tmp_path,monkeypatch,wrong_origin):
    from test_flash_alcohol import feed
    from beer_system.flash_alcohol import profile
    from beer_system.flash_shops import bind_search_navigation
    b,search,entry=chain(tmp_path,monkeypatch);cfg=profile()
    label=b['location_label'];short=label[:4]
    root=ET.parse(search).getroot()
    for node in root.iter():
        if node.get('resource-id')==LOCATION_ID:node.set('text',short)
    short_path=make_capture(tmp_path,monkeypatch,'short_search',ET.tostring(root,encoding='unicode'),
        'flash_liquor_search_results_loaded',SEARCH_ACTIVITY,'2026-11-06T12:04:00+08:00',channel='flash')
    with pytest.raises(ValueError,match='location_or_query_mismatch'):
        record_shop_results(b['city_context_id'],short_path,'酒行')
    origin=make_capture(tmp_path,monkeypatch,'origin',feed('另一公共地址' if wrong_origin else label),
        'flash_shop_search_origin',cfg['directory_activity'],'2026-11-06T12:03:30+08:00',channel='flash')
    with pytest.raises(ValueError,match='locked_search_navigation_required'):
        bind_search_navigation(b['city_context_id'],origin,short_path,'酒行')
    if wrong_origin:
        with pytest.raises(ValueError,match='address_chain_mismatch'):
            bind_search_navigation(b['city_context_id'],origin,short_path,'酒行',_locked_navigation=True)
        assert not rows('SELECT * FROM flash_search_navigation_proofs')
    else:
        proof=bind_search_navigation(b['city_context_id'],origin,short_path,'酒行',_locked_navigation=True)
        assert proof['search_header_truncated']
        assert record_shop_results(b['city_context_id'],short_path,'酒行')['specialist_candidates']==1
        out=tmp_path/'navigation-export';report=export_liquor_catalogue(out)
        with (out/'search_navigation_proofs.csv').open(encoding='utf-8-sig') as handle:proofs=list(csv.DictReader(handle))
        assert report['search_navigation_proof_count']==1 and proofs[0]['displayed_location']==short


def test_observed_seven_field_header_keeps_branch_and_rejects_bad_sales():
    from beer_system.retail_observations import parse_retail_header
    root=ET.fromstring(header())
    for parent in root.iter():
        for child in list(parent):
            if child.get('text')=='商家服务水平':parent.remove(child)
    xml=ET.tostring(root,encoding='unicode')
    result=parse_retail_header(xml)
    assert result['shop_name_raw']=='示例酒铺（非真实）'
    for node in root.iter():
        if node.get('text')=='月售':node.set('text','商品销量')
    with pytest.raises(ValueError,match='header_unverified'):
        parse_retail_header(ET.tostring(root,encoding='unicode'))


def test_open_shop_never_starts_browser_for_restaurant_or_blocked_device(monkeypatch):
    from contextlib import nullcontext
    from appium import webdriver
    from beer_system.flash_shops import open_visible_specialist
    import beer_system.device_gate as gate
    import beer_system.device_lock as lock
    monkeypatch.setenv('ANDROID_UDID','test-device')
    monkeypatch.setattr(webdriver,'Remote',lambda *a,**kw:pytest.fail('Must not attach or navigate'))
    with pytest.raises(ValueError,match='specialist_shop_required'):
        open_visible_specialist('context','示例火锅餐厅')
    monkeypatch.setattr(lock,'device_lock',lambda *a:nullcontext())
    def blocked(*a):raise RuntimeError('manual_review_required')
    monkeypatch.setattr(gate,'assert_device_allowed',blocked)
    with pytest.raises(RuntimeError,match='manual_review_required'):
        open_visible_specialist('context','酒小二（单元测试店）')


def test_latest_goods_never_fills_new_conditional_price_from_old_valid_price():
    from beer_system.liquor_catalogue import latest_observed_products
    old={'city_code':'510100','sampling_location':'公共广场','channel':'flash','store':'示例酒铺',
         'name':'示例啤酒500ml','sku_id':None,'price':'8','original_price':'10',
         'fetched_at':'2026-11-07T08:00:00+08:00','price_status':'observed_price_passed_rules'}
    newer={**old,'price':None,'fetched_at':'2026-11-07T00:01:00Z','price_status':'excluded_see_price_audit'}
    tied={**newer,'original_price':'12'}
    other={**newer,'sampling_location':'另一公共广场'}
    result=latest_observed_products([newer,old,newer,tied,other])
    assert len(result)==3 and all(p['price'] is None for p in result)
    source_tied={**newer,'source_review_status':'review_required','source_review_reasons':'main:blocked_capture'}
    assert len(latest_observed_products([newer,source_tied]))==2


@pytest.mark.parametrize('value',['买3罐¥9.13/罐','¥68','前1瓶¥0.1','月售11','选规格','3人想买','6罐总价¥39.6'])
def test_clipped_price_or_sales_row_is_never_a_product_name(value):
    from beer_system.flash_store_menu import is_store_product_name
    assert not is_store_product_name(value)


def test_business_hours_are_not_parsed_as_the_shop_name(tmp_path,monkeypatch):
    from beer_system.flash_shops import parse_shop_results
    b,search,entry=chain(tmp_path,monkeypatch)
    xml=search.read_text(encoding='utf-8')
    xml=xml.replace('text="月售1000+"','text="09:00后配送"/><android.widget.TextView text="月售1000+"')
    result=parse_shop_results(xml)
    assert result[0]['shop_name_raw']=='酒小二（单元测试店）'


def test_sidebar_category_index_does_not_include_product_titles():
    from beer_system.flash_store_menu import sidebar_categories
    r=ET.Element('hierarchy',{'bounds':'[0,0][1080,2208]'})
    outer=ET.SubElement(r,'android.widget.ScrollView',{'class':'android.widget.ScrollView','scrollable':'true','bounds':'[0,0][1080,2208]'})
    side=ET.SubElement(outer,'android.widget.ScrollView',{'class':'android.widget.ScrollView','scrollable':'true','bounds':'[0,400][230,2000]'})
    for text in ('白酒','冰镇啤酒','葡萄酒'):
        ET.SubElement(side,'android.widget.TextView',{'class':'android.widget.TextView','text':text})
    ET.SubElement(outer,'android.widget.TextView',{'class':'android.widget.TextView','text':'示例商品500ml'})
    assert sidebar_categories(ET.tostring(r,encoding='unicode'))==['白酒','冰镇啤酒','葡萄酒']
