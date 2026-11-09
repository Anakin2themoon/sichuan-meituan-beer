import pytest
from test_flash_shops_menu import chain
import beer_system.flash_menu_batch as batch
from beer_system.flash_shops import record_shop_results


@pytest.mark.parametrize('menu_status',['partial','blocked','needs_review'])
def test_menu_batch_reads_classifications_and_only_returns_after_normal_partial_result(tmp_path,monkeypatch,menu_status):
    b,search,entry=chain(tmp_path,monkeypatch)
    record_shop_results(b['city_context_id'],search,'酒行')
    monkeypatch.setattr(batch,'ROOT',tmp_path);monkeypatch.setenv('ANDROID_UDID','synthetic-test-device')
    calls=[]
    def open_shop(*a):
        calls.append('entry');return {'session_id':'test-session','entry_evidence_id':entry.stem}
    def menu(*a,**kw):
        calls.append('menu')
        assert kw['traverse_categories'] and kw['page_limit']==12
        return {'status':menu_status,'pages':2,'evidence_ids':[entry.stem]}
    def restore(*a):
        calls.append('return');return {'status':'search_restored'}
    monkeypatch.setattr(batch,'open_visible_specialist',open_shop)
    monkeypatch.setattr(batch,'collect_store_pages',menu)
    monkeypatch.setattr(batch,'return_store_to_search',restore)
    r=batch.collect_visible_shop_menus(b['city_context_id'],{'city_context_id':b['city_context_id'],
        'query':'酒行','evidence_ids':[search.stem]},page_limit=12,output=tmp_path/'batch.json')
    assert r['status']==menu_status and len(r['steps'])==1
    assert calls==(['entry','menu','return'] if menu_status=='partial' else ['entry','menu'])
    assert not r['all_shops_verified'] and not r['all_store_products_verified'] and not r['all_variants_verified']


def test_menu_batch_requires_matching_search_context_before_any_entry(tmp_path,monkeypatch):
    monkeypatch.setattr(batch,'open_visible_specialist',lambda *a:pytest.fail('Mismatched search must not navigate'))
    with pytest.raises(ValueError,match='search_report_required'):
        batch.collect_visible_shop_menus('right',{'city_context_id':'wrong','evidence_ids':['entry']})


def test_empty_search_footer_restores_specialists_before_declaring_no_visible_candidates(tmp_path,monkeypatch):
    import xml.etree.ElementTree as ET
    from test_food_live import make_capture
    from beer_system.flash_shops import RESULT_LIST,SEARCH_ACTIVITY
    b,search,entry=chain(tmp_path,monkeypatch)
    root=ET.parse(search).getroot()
    for node in root.iter():
        if node.get('resource-id')==RESULT_LIST:
            for child in list(node):node.remove(child)
    footer=make_capture(tmp_path,monkeypatch,'footer',ET.tostring(root,encoding='unicode'),
        'flash_liquor_shop_search_scroll',SEARCH_ACTIVITY,'2026-11-06T12:04:20+08:00',channel='flash')
    restored=make_capture(tmp_path,monkeypatch,'restored',search.read_text(encoding='utf-8'),
        'flash_liquor_shop_search_scroll',SEARCH_ACTIVITY,'2026-11-06T12:04:30+08:00',channel='flash')
    monkeypatch.setattr(batch,'ROOT',tmp_path);calls=[]
    monkeypatch.setattr(batch,'restore_specialist_search_view',lambda *a,**kw:{'status':'specialist_visible','evidence_id':restored.stem,'scrolls':1})
    monkeypatch.setattr(batch,'open_visible_specialist',lambda *a:calls.append(a[1]) or {'session_id':'test','entry_evidence_id':entry.stem})
    monkeypatch.setattr(batch,'collect_store_pages',lambda *a,**kw:{'status':'partial','evidence_ids':[entry.stem]})
    monkeypatch.setattr(batch,'return_store_to_search',lambda *a:{'status':'search_restored'})
    r=batch.collect_visible_shop_menus(b['city_context_id'],{'city_context_id':b['city_context_id'],'query':'酒行','evidence_ids':[footer.stem]})
    assert r['status']=='partial' and calls==['酒小二（单元测试店）']
    assert r['search_restoration']['scrolls']==1 and len(r['steps'])==1

def test_named_target_never_opens_another_branch(tmp_path,monkeypatch):
    b,search,entry=chain(tmp_path,monkeypatch)
    monkeypatch.setattr(batch,'ROOT',tmp_path)
    monkeypatch.setattr(batch,'open_visible_specialist',lambda *a,**kw:pytest.fail('wrong branch opened'))
    monkeypatch.setattr(batch,'restore_specialist_search_view',lambda *a,**kw:{'status':'no_visible_specialist'})
    r=batch.collect_visible_shop_menus(b['city_context_id'],{'city_context_id':b['city_context_id'],
        'query':'酒行','evidence_ids':[search.stem]},target_store_name='酒小二（不同分店）')
    assert r['steps']==[] and not r['all_store_products_verified']


def test_named_target_restores_earlier_pages_even_when_another_branch_is_visible(tmp_path,monkeypatch):
    b,search,entry=chain(tmp_path,monkeypatch)
    monkeypatch.setattr(batch,'ROOT',tmp_path)
    restored=[]
    def restore(*args,**kwargs):
        restored.append(kwargs['target_store_name'])
        return {'status':'no_visible_specialist'}
    monkeypatch.setattr(batch,'restore_specialist_search_view',restore)
    monkeypatch.setattr(batch,'open_visible_specialist',lambda *a,**kw:pytest.fail('wrong branch opened'))
    r=batch.collect_visible_shop_menus(b['city_context_id'],{'city_context_id':b['city_context_id'],
        'query':'酒行','evidence_ids':[search.stem]},target_store_name='酒小二（目标分店）')
    assert restored==['酒小二（目标分店）'] and r['steps']==[]


def test_timeboxed_menu_preserves_other_candidates_for_fresh_address(tmp_path,monkeypatch):
    b,search,entry=chain(tmp_path,monkeypatch)
    monkeypatch.setattr(batch,'ROOT',tmp_path)
    stores=['酒小二（单元测试店）','酒小二（待补查分店）']
    monkeypatch.setattr(batch,'parse_shop_results',lambda xml:[dict(shop_name_raw=s) for s in stores])
    opened=[]
    monkeypatch.setattr(batch,'open_visible_specialist',lambda *a,**kw:opened.append(a[1]) or
        dict(session_id='session',entry_evidence_id=entry.stem))
    monkeypatch.setattr(batch,'collect_store_pages',lambda *a,**kw:dict(status='partial',evidence_ids=[entry.stem],refresh_required=True))
    monkeypatch.setattr(batch,'return_store_to_search',lambda *a:dict(status='search_restored'))
    report=batch.collect_visible_shop_menus(b['city_context_id'],dict(city_context_id=b['city_context_id'],
        query='酒行',evidence_ids=[search.stem]),shop_limit=2,merchant_scope='beer_all_merchants')
    assert opened==[stores[0]] and report['pending_menu_candidates']==[stores[1]]
    assert report['status']=='partial' and report['fresh_address_required']
    assert not report['all_store_products_verified']
