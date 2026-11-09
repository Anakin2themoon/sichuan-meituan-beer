import json
import pytest
import beer_system.city_collection as module
from beer_system.store import rows


def test_sichuan_city_plan_is_complete_dictionary_without_starting_app():
    plan=module.city_plan()
    assert len(plan['cities'])==21
    assert sum(c['district_count'] for c in plan['cities'])==183
    targets=module.district_targets('510100',20)
    assert len(targets)==20 and all(t['city_code']=='510100' for t in targets)
    preview=module.collect_city(execute=False)
    assert not preview['auto_running'] and not rows('SELECT * FROM city_collection_runs')
    assert not rows('SELECT * FROM locations')


def fake_targets(monkeypatch,count):
    monkeypatch.setenv('ANDROID_UDID','test-device')
    monkeypatch.setattr(module,'assert_collection_enabled',lambda:None)
    districts=module.rows("SELECT code,name FROM areas WHERE parent_code='510100' AND level='district' ORDER BY code LIMIT ?",(count,))
    monkeypatch.setattr(module,'district_targets',lambda *a,**kw:[{**d,'city_name':'成都市','query':'公共商场'} for d in districts])
    monkeypatch.setattr(module,'route_to_food',lambda:None)


def test_separate_district_failure_is_recorded_then_next_region_can_run(tmp_path,monkeypatch):
    fake_targets(monkeypatch,2);calls=[]
    def address(target):
        calls.append(target.district_code)
        return {'status':'needs_review','reason':'candidate_region_unconfirmed'} if len(calls)==1 else {'status':'address_confirmed','candidate':{'label':'公共商场'}}
    monkeypatch.setattr(module,'run_food_address',address)
    monkeypatch.setattr(module,'navigate',lambda *a,**kw:{'city_context_id':'ctx','location_label':'公共商场'})
    monkeypatch.setattr(module,'collect_visible_flash',lambda *a:{'status':'partial','pages':2})
    path=tmp_path/'city.json';result=module.collect_city(execute=True,output=path)
    assert len(result['steps'])==2 and result['steps'][0]['status']=='needs_review'
    assert result['steps'][1]['status']=='partial' and not result['coverage_complete']
    assert len(rows('SELECT * FROM city_collection_steps'))==2
    assert json.loads(path.read_text(encoding='utf-8'))==result


def test_three_unresolved_districts_stop_instead_of_looping(tmp_path,monkeypatch):
    fake_targets(monkeypatch,10)
    monkeypatch.setattr(module,'run_food_address',lambda _: {'status':'needs_review','reason':'candidate_region_unconfirmed'})
    result=module.collect_city(execute=True,output=tmp_path/'city.json')
    assert len(result['steps'])==3 and result['status']=='needs_review'


def test_verification_stops_all_remaining_regions(tmp_path,monkeypatch):
    fake_targets(monkeypatch,5)
    monkeypatch.setattr(module,'run_food_address',lambda _: {'status':'blocked','reason':'身份核实'})
    result=module.collect_city(execute=True,output=tmp_path/'city.json')
    assert result['status']=='blocked' and len(result['steps'])==1 and not result['auto_retry']


def test_reject_wrong_province_city_and_excessive_limits():
    with pytest.raises(ValueError):module.district_targets('110100')
    with pytest.raises(ValueError):module.district_targets(limit=100)


def test_paused_city_execution_stops_before_run_record(monkeypatch):
    from beer_system.collection_control import CollectionPaused
    monkeypatch.setattr(module,'assert_collection_enabled',lambda:(_ for _ in ()).throw(CollectionPaused('paused')))
    before=len(rows('SELECT * FROM city_collection_runs'))
    with pytest.raises(CollectionPaused):module.collect_city(execute=True)
    assert len(rows('SELECT * FROM city_collection_runs'))==before


def test_all_products_scope_does_not_apply_beer_filter(tmp_path,monkeypatch):
    fake_targets(monkeypatch,1);calls=[]
    monkeypatch.setattr(module,'run_food_address',lambda _: {'status':'address_confirmed','candidate':{'label':'公共商场'}})
    monkeypatch.setattr(module,'navigate',lambda *a,**kw:{'city_context_id':'ctx','location_label':'公共商场'})
    def collect(*args,**kwargs):
        calls.append(kwargs);return {'status':'partial','pages':2}
    monkeypatch.setattr(module,'collect_visible_flash',collect)
    monkeypatch.setattr(module,'collect_shop_search',lambda *a,**kw:{'status':'partial','pages':1})
    module.collect_city(execute=True,product_scope='all',output=tmp_path/'city.json')
    assert calls==[{'subcategory':None}]
    assert json.loads(rows('SELECT config_json FROM city_collection_runs')[0]['config_json'])['product_scope']=='all'


def test_city_with_no_successful_directory_is_needs_review(monkeypatch):
    fake_targets(monkeypatch,1)
    monkeypatch.setattr(module,'run_food_address',lambda _: {'status':'needs_review','reason':'unobserved_layout'})
    result=module.collect_city(execute=True)
    assert result['status']=='needs_review'


def test_failed_city_switch_stops_city_without_repeating_for_other_counties(monkeypatch):
    fake_targets(monkeypatch,5)
    monkeypatch.setattr(module,'run_food_address',lambda _: {'status':'needs_review',
        'reason':'city_not_in_bounded_alphabetical_view','trace':[{'state':'select_city_before'}]})
    r=module.collect_city(execute=True)
    assert len(r['steps'])==1 and r['reason']=='city_selection_unresolved'


def test_old_city_readback_does_not_skip_full_goods_shop_discovery(tmp_path,monkeypatch):
    from test_flash_alcohol import context
    from beer_system.flash_alcohol import bind_visible_chengdu
    label,main,flash=context(tmp_path,monkeypatch);bind_visible_chengdu(main,flash)
    assert len(module.district_targets('510100',20))==19
    targets=module.district_targets('510100',20,require_shop_search=True)
    assert len(targets)==20
    assert any(t['previous_city_readback'] and not t['previous_shop_search'] for t in targets)


def test_foreground_app_failure_stops_city_before_other_districts(monkeypatch):
    fake_targets(monkeypatch,5)
    def route():raise ValueError('unexpected_package')
    monkeypatch.setattr(module,'route_to_food',route)
    r=module.collect_city(execute=True)
    assert len(r['steps'])==1 and r['reason']=='device_context_requires_review'


def test_search_only_district_is_retained_for_menu_phase(tmp_path,monkeypatch):
    from test_flash_shops_menu import chain
    from beer_system.flash_shops import record_shop_results
    b,search,_=chain(tmp_path,monkeypatch)
    record_shop_results(b['city_context_id'],search,'酒行')
    assert len(module.district_targets('510100',20,require_shop_search=True))==19
    targets=module.district_targets('510100',20,require_shop_search=True,require_menu=True)
    assert len(targets)==20
    assert any(t['previous_shop_search'] and not t['previous_menu_observation'] for t in targets)
    from beer_system.flash_store_menu import bind_store_entry,record_store_page
    from beer_system.store import rows
    _,_,entry=chain(tmp_path,monkeypatch)
    s=bind_store_entry(rows('SELECT id FROM flash_shop_discoveries')[0]['id'],entry);record_store_page(s['session_id'],entry)
    assert len(module.district_targets('510100',20,require_menu=True))==19
    assert len(module.district_targets('510100',20,require_menu=True,require_native_source=True))==20


def test_menu_verification_stops_city_before_next_district(monkeypatch):
    fake_targets(monkeypatch,2)
    monkeypatch.setattr(module,'run_food_address',lambda _: {'status':'address_confirmed','candidate':{'label':'公共商场'}})
    monkeypatch.setattr(module,'navigate',lambda *a,**kw:{'city_context_id':'ctx','location_label':'公共商场'})
    monkeypatch.setattr(module,'collect_visible_flash',lambda *a,**kw:{'status':'partial','pages':1})
    monkeypatch.setattr(module,'collect_shop_search',lambda *a,**kw:{'status':'partial','query':'酒行','city_context_id':'ctx','evidence_ids':['search']})
    monkeypatch.setattr(module,'collect_visible_shop_menus',lambda *a,**kw:{'status':'blocked','reason':'身份核实'})
    r=module.collect_city(execute=True,product_scope='all',menu_shop_limit=1)
    assert r['status']=='blocked' and len(r['steps'])==1
    assert r['steps'][0]['stage']=='visible_shop_menus'


def test_native_service_chain_uses_confirmation_and_never_calls_legacy_main(monkeypatch):
    fake_targets(monkeypatch,1);calls=[]
    monkeypatch.setattr(module,'route_to_food',lambda:pytest.fail('Must not visit legacy main route'))
    monkeypatch.setattr(module,'navigate',lambda *a,**kw:pytest.fail('Must not visit legacy main route'))
    monkeypatch.setattr(module,'open_public_service',lambda dest:calls.append(dest))
    monkeypatch.setattr(module,'run_food_address',lambda _: {'status':'address_confirmed','candidate':{'label':'公共商场'},
        'confirmation':{'confirmation_id':'native-receipt'}})
    def flash(receipt,city):
        calls.append((receipt,city));return {'city_context_id':'ctx','location_label':'公共商场'}
    monkeypatch.setattr(module,'native_flash_after_food',flash)
    monkeypatch.setattr(module,'collect_visible_flash',lambda *a,**kw:{'status':'partial','pages':1})
    r=module.collect_city(execute=True,native_service_chain=True)
    assert r['status']=='partial' and calls==['food',('native-receipt','510100')]


def test_broad_beer_scope_reaches_search_and_menu(monkeypatch):
    fake_targets(monkeypatch,1);calls=[]
    monkeypatch.setattr(module,'run_food_address',lambda _: {'status':'address_confirmed','candidate':{'label':'公共商场'}})
    monkeypatch.setattr(module,'navigate',lambda *a,**kw:{'city_context_id':'ctx','location_label':'公共商场'})
    monkeypatch.setattr(module,'collect_visible_flash',lambda *a,**kw:{'status':'partial','pages':1})
    def search(context,query,**kwargs):
        calls.append(query)
        return {'status':'partial','query':query,'city_context_id':context,'evidence_ids':['search']}
    def menus(*a,**kwargs):
        calls.append(kwargs['merchant_scope'])
        return {'status':'partial'}
    monkeypatch.setattr(module,'collect_shop_search',search)
    monkeypatch.setattr(module,'collect_visible_shop_menus',menus)
    result=module.collect_city(execute=True,product_scope='all',menu_shop_limit=3,
                               merchant_scope='beer_all_merchants',shop_query='啤酒')
    assert result['status']=='partial'
    assert calls==['啤酒','beer_all_merchants']
