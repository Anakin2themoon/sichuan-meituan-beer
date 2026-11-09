import json
from pathlib import Path
import pytest
from beer_system.detail_region import DetailRegionRun
from beer_system.detail_region_worker import collect_entered_store,run_region_details


def test_native_city_selection_uses_code_label_not_workbook_short_name(monkeypatch):
    from beer_system.detail_region_worker import native_city_name
    monkeypatch.setattr('beer_system.detail_region_worker.rows',lambda sql,args:[{'name':'成都市'}] if args==('510100',) else [])
    assert native_city_name({'city_code':'510100','city':'成都'})=='成都市'
    with pytest.raises(ValueError):native_city_name({'city_code':'invalid','city':'成都'})


def test_direct_mode_never_dispatches_legacy_cart_or_variant_enumeration(tmp_path,monkeypatch):
    run,state=setup_run(tmp_path,monkeypatch);fake_navigation(monkeypatch)
    run.data['active_collection_mode']='direct_buy_default_v2'
    calls=[]
    class Direct:
        def __init__(self,*args):pass
        def inspect_twice(self,name):
            calls.append(name)
            return {'identity':{'name':name},'status':'verified_twice',
                    'checks':[{'default_options':{'温度':'常温'}},{'default_options':{'温度':'常温'}}]}
    monkeypatch.setattr('beer_system.direct_buy_ui.DirectBuyUI',Direct)
    monkeypatch.setattr('beer_system.detail_region_worker.DetailItemUI',lambda *a,**kw:pytest.fail('legacy cart forbidden'))
    collect_entered_store(run,state)
    assert calls==['测试啤酒甲','测试啤酒乙']
    assert state['status']=='complete'
    assert all(len(p['variants'])==1 for p in state['products'].values())


def test_direct_recheck_keeps_completed_and_requeues_only_gaps(tmp_path,monkeypatch):
    from beer_system.detail_region_worker import queue_direct_rechecks
    run,state=setup_run(tmp_path,monkeypatch)
    run.data['active_collection_mode']='direct_buy_default_v2'
    state.update(status='visited_with_gaps',products={
        'done':{'status':'complete'},'gap':{'status':'collected_with_gaps'}},
        traversal={'categories':{'old':{'end_verified':True}},'current_category':None})
    state['current_product_key']='gap'
    queue_direct_rechecks(run)
    assert state['products']['done']['status']=='complete'
    assert state['products']['gap']['status']=='pending'
    assert state['status']=='pending' and state['recheck_round']==1
    assert 'current_product_key' not in state
    queue_direct_rechecks(run)
    assert state['recheck_round']==1  # not a hot retry loop


def test_native_refresh_replays_current_direct_category_and_keeps_completed_products(tmp_path,monkeypatch):
    import beer_system.detail_region_worker as module
    run,state=setup_run(tmp_path,monkeypatch)
    run.data['active_collection_mode']='direct_buy_default_v2'
    state.update(products={'done':{'status':'complete'}},current_product_key='done',
                 traversal={'current_category':'推荐','categories':{'推荐':{
                     'page':4,'expected_signature':['old'],'page_signatures':{'4':['old']},'native_end_reported':True}}})
    state['navigation_intent']={'kind':'product_scroll','before_evidence_id':'old'}
    monkeypatch.setattr(module,'assert_no_dirty_transactions',lambda r:None)
    monkeypatch.setattr(module,'prepare_store',lambda *args:None)
    calls=[]
    def navigate(store,category=None,**kw):
        calls.append(category);return {'signature':['new'],'evidence_id':'fresh'}
    monkeypatch.setattr(module,'navigate_menu',navigate)
    module.refresh_entered_store(run,state)
    assert calls==['推荐'] and state['products']['done']['status']=='complete'
    assert state['traversal']['categories']['推荐']['page']==0
    assert state['traversal']['categories']['推荐']['expected_signature']==['new']
    assert 'current_product_key' not in state
    assert 'navigation_intent' not in state
    assert state['menu_replays'][-1]['interrupted_navigation']['before_evidence_id']=='old'


def setup_run(tmp_path,monkeypatch):
    monkeypatch.setattr('beer_system.detail_region.ROOT',tmp_path)
    target=dict(target_id='a',region='成都大区',province='四川省',city='成都',city_code='510100',store='测试店',source_sha256='test')
    monkeypatch.setattr('beer_system.detail_region.load_targets',lambda p:[target])
    run=DetailRegionRun.create('test',tmp_path/'result'/'test');state=run.activate('a')
    state.update(flash_context={'location_label':'测试点'},store_session={'entry_evidence_id':'test'})
    monkeypatch.setenv('ANDROID_UDID','test')
    monkeypatch.setattr('beer_system.detail_region_worker.assert_device_allowed',lambda d:None)
    return run,state


def fake_navigation(monkeypatch):
    events=[]
    def navigate(store,category=None,scroll=None):
        events.append((category,scroll))
        cards=[{'product_name_raw':name,'beer_classification':'beer'} for name in ['测试啤酒甲','测试啤酒乙']]
        return {'cards':cards,'signature':[c['product_name_raw'] for c in cards],
                'before_viewport_anchors':{'products':'fixed-products','categories':'fixed-categories'},
                'viewport_anchors':{'products':'fixed-products','categories':'fixed-categories'},
                'categories':['推荐'],'can_scroll_more':False if scroll else None,'evidence_id':'test'}
    monkeypatch.setattr('beer_system.detail_region_worker.navigate_menu',navigate)
    return events


def test_five_row_sampling_quota_stops_after_persisted_item_not_full_menu(tmp_path,monkeypatch):
    from beer_system.detail_region_worker import SampleQuotaReached
    run,state=setup_run(tmp_path,monkeypatch);events=fake_navigation(monkeypatch)
    run.data.update(active_collection_mode='direct_buy_default_v2',sample_limit=1)
    calls=[]
    class UI:
        def __init__(self,*a,**kw):pass
        def inspect_twice(self,name):
            calls.append(name);run.data['direct_verified_products']=1
            return {'status':'verified_twice','identity':{'name':name},'checks':[{'default_options':{}}]}
    monkeypatch.setattr('beer_system.direct_buy_ui.DirectBuyUI',UI)
    monkeypatch.setattr(run,'save',lambda:None)
    with pytest.raises(SampleQuotaReached):collect_entered_store(run,state)
    assert calls==['测试啤酒甲'] and (None,'products') not in events
    assert not state['menu_end_verified'] and run.data['completed_stores']==0


def fake_items(monkeypatch,fail_on=None):
    calls=[];last={}
    class UI:
        def __init__(self,*a,**k):pass
        def execute(self,name,options=None):
            if options is None:
                calls.append(('enumerate',name))
                return {'dialog':{'groups':[{'name':'温度','options':['常温','冰镇']}]}}
            calls.append((name,options['温度']))
            if fail_on==(name,options['温度']):raise ValueError('amounts_missing_hold_same_item:coupon')
            last.update(item_transaction_id=str(len(calls)),restored_evidence='test')
            return {'status':'complete','identity':{'name':name,'variant':options['温度']}}
    class Ledger:
        def __init__(self,*a):pass
        def read(self):return last
    monkeypatch.setattr('beer_system.detail_region_worker.DetailItemUI',UI)
    monkeypatch.setattr('beer_system.detail_region_worker.ItemLedger',Ledger)
    return calls


def test_all_products_and_options_before_category_end(tmp_path,monkeypatch):
    run,state=setup_run(tmp_path,monkeypatch);nav=fake_navigation(monkeypatch);calls=fake_items(monkeypatch)
    collect_entered_store(run,state)
    assert calls==[('enumerate','测试啤酒甲'),('测试啤酒甲','常温'),('测试啤酒甲','冰镇'),
                   ('enumerate','测试啤酒乙'),('测试啤酒乙','常温'),('测试啤酒乙','冰镇')]
    assert state['status']=='complete'
    assert state['menu_end_verified'] and state['categories_end_verified'] and state['all_variants_verified']
    assert sum(len(p['variants']) for p in state['products'].values())==4
    assert (None,'products') in nav and (None,'categories') in nav


def test_failed_variant_prevents_next_product_or_scroll(tmp_path,monkeypatch):
    run,state=setup_run(tmp_path,monkeypatch);nav=fake_navigation(monkeypatch)
    calls=fake_items(monkeypatch,('测试啤酒甲','冰镇'))
    with pytest.raises(ValueError,match='amounts_missing'):collect_entered_store(run,state)
    assert all('乙' not in str(c) for c in calls)
    assert (None,'products') not in nav and (None,'categories') not in nav
    assert state['status']!='complete'
    assert not state['all_variants_verified']


def test_user_authorized_minimum_deferral_continues_but_store_has_gaps(tmp_path,monkeypatch):
    import beer_system.detail_region_worker as module
    run,state=setup_run(tmp_path,monkeypatch);fake_navigation(monkeypatch);calls=fake_items(monkeypatch)
    base=module.DetailItemUI
    class WithDeferral(base):
        def execute(self,name,options=None):
            result=super().execute(name,options)
            if options and options['温度']=='常温':result['status']='deferred_below_minimum'
            return result
    monkeypatch.setattr(module,'DetailItemUI',WithDeferral)
    run.data['policy_rules']={'below_minimum_null_continue':True}
    collect_entered_store(run,state)
    assert ('测试啤酒甲','冰镇') in calls and ('测试啤酒乙','常温') in calls
    assert state['status']=='visited_with_gaps' and state['all_variants_attempted']
    assert not state['all_variants_verified'] and not run.data['all_region_complete']


def test_device_block_stops_before_native_navigation(tmp_path,monkeypatch):
    run,state=setup_run(tmp_path,monkeypatch)
    monkeypatch.setattr('beer_system.detail_region_worker.assert_collection_enabled',lambda:None)
    def blocked(device):raise RuntimeError('device_blocked_manual_review_required:H403')
    monkeypatch.setattr('beer_system.detail_region_worker.assert_device_allowed',blocked)
    monkeypatch.setattr('beer_system.detail_region_worker.prepare_store',lambda *a:pytest.fail('must not navigate'))
    result=run_region_details(run.directory)
    assert result['status']=='blocked' and not result['auto_running'] and result['worker_pid'] is None
    assert result['scope']['stores']==1 and result['complete_item_quotes']==0


def test_crash_after_deferred_archive_restores_checkpoint_without_add(tmp_path,monkeypatch):
    import beer_system.detail_region_worker as module
    run,state=setup_run(tmp_path,monkeypatch)
    saved={'status':'deferred_below_minimum','owned_quantity':0,'restore_verified':True,
           'item_transaction_id':'test-tx','restored_evidence':'test','identity':{'name':'测试啤酒甲','variant':'常温'},
           'deferred_record':{'target_id':'a','name':'测试啤酒甲','variant_options':{'温度':'常温'}}}
    class Ledger:
        def __init__(self,*a):pass
        def read(self):return saved
    monkeypatch.setattr(module,'ItemLedger',Ledger)
    variant={'options':{'温度':'常温'},'status':'running'}
    assert module.reconcile_variant_checkpoint(run,state,{'menu_name_raw':'0测试啤酒甲'},variant)
    assert variant['status']=='deferred_below_minimum' and variant['recovered_from_transaction']
    assert not module.reconcile_variant_checkpoint(run,state,{'menu_name_raw':'测试啤酒甲'},{'options':{'温度':'冰镇'}})
    saved['owned_quantity']=1
    assert not module.reconcile_variant_checkpoint(run,state,{'menu_name_raw':'测试啤酒甲'},{'options':{'温度':'常温'}})
