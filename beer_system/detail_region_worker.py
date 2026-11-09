"""Full business-region scheduler using complete item transactions.

No list-price fallback. Unfinished item transactions always hold the batch.
"""
import hashlib
import itertools
import json
import os
import re
from pathlib import Path
from datetime import datetime,timezone
from .detail_region import DetailRegionRun
from .detail_item_ui import DetailItemUI
from .detail_menu import navigate_menu
from .device_gate import assert_device_allowed
from .collection_control import assert_collection_enabled
from .device_lock import device_lock
from .device_session import reuse_device_session
from .item_transaction import ItemLedger
from .store import rows,now


class CollectorRestartRequested(Exception):pass
class SampleQuotaReached(Exception):pass


def check_restart_request(run):
    path=run.directory/'control.json'
    if not path.exists():return
    request=json.loads(path.read_text(encoding='utf-8'))
    if request.get('action')!='restart_worker' or request.get('status')!='requested':return
    assert_no_dirty_transactions(run)
    from .detail_region import atomic_json
    atomic_json(path,{**request,'status':'acknowledged','acknowledged_at':now()})
    raise CollectorRestartRequested('restart_at_persisted_empty_menu_boundary')


def requeue_weak_menu_ends(run):
    if run.data.get('active_collection_mode')!='direct_buy_default_v2':return
    for state in run.data['states']:
        traversal=state.get('traversal',{})
        weak=any(c.get('end_verified') and not c.get('end_viewport_anchor') for c in traversal.get('categories',{}).values())
        weak=weak or (state.get('categories_end_verified') and not traversal.get('sidebar_end_anchor'))
        if not weak:continue
        state.setdefault('legacy_menu_end_checkpoints',[]).append(traversal)
        state.update(status='pending',stage='menu_end_recheck_required',traversal={
            'categories':{},'current_category':None,'sidebar_end_verified':False},
            menu_end_verified=False,categories_end_verified=False,all_variants_verified=False)
        state.pop('current_product_key',None)
        if 'navigation_intent' in state:
            state.setdefault('legacy_navigation_intents',[]).append(state.pop('navigation_intent'))
    run.save()


def assert_no_dirty_transactions(run):
    direct_intent=run.directory/'direct_buy_default'/'ui_intent.json'
    if direct_intent.exists() and json.loads(direct_intent.read_text(encoding='utf-8')).get('status')!='idle':
        raise ValueError('direct_buy_interrupted_ui_requires_recovery')
    for path in (run.directory/'stores').glob('*/current_item.json'):
        value=json.loads(path.read_text(encoding='utf-8'))
        # A safely restored failure may navigate back to the SAME source store
        # for another attempt. It never unlocks another product or source row.
        current=run.data.get('current_target_id')
        if (current and path.parent.resolve()==run.store_directory(current).resolve()
            and value['status']=='incomplete_restored' and value.get('owned_quantity')==0
            and value.get('restore_verified')):continue
        if value['status'] not in {'complete','deferred_below_minimum'}:
            raise ValueError('unfinished_item_requires_recovery:'+str(path))


def native_city_name(target):
    """Workbook aliases are provenance; native selectors need official labels."""
    cities=rows("SELECT name FROM areas WHERE level='city' AND code=?",(target['city_code'],))
    if len(cities)!=1:raise ValueError('native_city_code_not_unique')
    return cities[0]['name']


def entered_context_fresh(state,device):
    context=state.get('flash_context');session=state.get('store_session')
    if not context or not session or state.get('stage') not in {'store_verified','product_details'}:return False
    matches=rows('SELECT observed_at,device_id,city_code FROM flash_city_contexts WHERE id=?',(context['city_context_id'],))
    return bool(len(matches)==1 and matches[0]['device_id']==device and matches[0]['city_code']==state['target']['city_code']
                and 0<=(datetime.now(timezone.utc)-datetime.fromisoformat(matches[0]['observed_at'])).total_seconds()<900)


def reconcile_variant_checkpoint(run,state,product,variant):
    """A crash after transaction archive must not repeat the owned addition."""
    saved=ItemLedger(run.store_directory(state['target']['target_id'])).read()
    if not saved or saved.get('status') not in {'complete','deferred_below_minimum'}:return False
    if saved.get('owned_quantity')!=0 or not saved.get('restore_verified'):return False
    record=saved.get('quote') if saved['status']=='complete' else saved.get('deferred_record')
    if not record or record.get('target_id')!=state['target']['target_id'] or record.get('variant_options')!=variant['options']:
        return False
    if product['menu_name_raw'] not in {record.get('name'),'0'+record.get('name','')}:return False
    variant.update(status=saved['status'],item_transaction_id=saved['item_transaction_id'],
                   identity=saved['identity'],restored_evidence_id=saved['restored_evidence'],recovered_from_transaction=True)
    run.save();return True


def replay_direct_category(run,state,reason):
    current=state.get('traversal',{}).get('current_category')
    if current is None:
        intent=state.get('navigation_intent',{})
        if intent.get('kind')!='category':return
        current=intent['label']
    view=navigate_menu(state['target']['store'],category=current)
    category=state['traversal']['categories'].setdefault(current,{})
    state['traversal']['current_category']=current
    category.update(page=0,expected_signature=view['signature'],page_signatures={'0':view['signature']},end_verified=False)
    category.pop('native_end_reported',None);state.pop('current_product_key',None)
    interrupted_navigation=state.pop('navigation_intent',None)
    state.setdefault('menu_replays',[]).append({'reason':reason,'category':current,'page':0,
        'evidence_id':view['evidence_id'],'interrupted_navigation':interrupted_navigation})
    run.save()


def refresh_entered_store(run,state):
    """Renew native proof, then positively restore the saved category/page."""
    assert_no_dirty_transactions(run)
    traversal=state.get('traversal',{});current=traversal.get('current_category')
    prepare_store(run,state)
    if state['status']=='not_found':raise ValueError('previously_entered_branch_not_found_on_refresh')
    if current is None:return
    if run.data.get('active_collection_mode')=='direct_buy_default_v2':
        replay_direct_category(run,state,'fresh_native_context')
        state.setdefault('context_refreshes',[]).append({'category':current,'page':0,'replayed_from_start':True,
                                                       'evidence_id':state['menu_replays'][-1]['evidence_id']})
        run.save();return
    category=traversal['categories'][current]
    view=navigate_menu(state['target']['store'],category=current)
    if category['page']==0:
        # collect_entered_store verifies pending products before reconciling
        # page-zero recommendations; preserve that existing check.
        return
    history=category.get('page_signatures',{})
    for page in range(category['page']+1):
        expected=history.get(str(page))
        if expected is None or view['signature']!=expected:
            raise ValueError('refreshed_category_page_signature_mismatch')
        if page<category['page']:view=navigate_menu(state['target']['store'],scroll='products')
    state.setdefault('context_refreshes',[]).append({'category':current,'page':category['page'],'evidence_id':view['evidence_id']})
    run.save()


def district_search_priority(district,store):
    name=district['name']
    if name in store:return (0,district['code'])
    short=re.sub(r'(?:自治县|区|县|市)$','',name)
    return (1 if len(short)>=2 and short in store else 2,district['code'])


def prepare_store(run,state):
    from .native_flash import (open_public_service,native_flash_after_food,
                              FlashAddressReadbackPending,search_restored_flash_address)
    from .live_address import run_food_address
    from .location_navigation import AddressTarget
    from .flash_shops import collect_shop_search,open_visible_specialist,restore_specialist_search_view
    target=state['target'];device=os.environ['ANDROID_UDID']
    assert_device_allowed(device);assert_no_dirty_transactions(run)
    districts=rows("SELECT code,name FROM areas WHERE level='district' AND parent_code=? ORDER BY code",(target['city_code'],))
    if not districts:raise ValueError('source_city_has_no_district_plan')
    districts.sort(key=lambda d:district_search_priority(d,target['store']))
    # A known source branch gets its reviewed district first, without dropping
    # other districts from the search coverage if that branch is not found.
    if target['store']=='酒时送·啤酒·红酒.洋酒（天府广场店）' and target['city_code']=='510100':
        districts.sort(key=lambda d:0 if d['code']=='510104' else 1)
    attempts=state.setdefault('address_search_attempts',[])
    checked=0
    for district in districts:
        check_restart_request(run)
        assert_device_allowed(device)
        if any(a['district_code']==district['code'] and a['status']=='searched_not_found' for a in attempts):continue
        step={'district_code':district['code'],'status':'running','started_at':now()};attempts.append(step)
        state['stage']='native_address';run.save()
        open_public_service('food')
        city_name=native_city_name(target)
        address=run_food_address(AddressTarget(target['city_code'],city_name,district['code'],district['name'],
                                              city_name+' '+district['name']+' 商场','food'))
        step['address']=address;run.save()
        if run.data.get('sample_limit') and address['status']=='public_poi_not_found':
            step['address_query_attempts']=[address]
            address=run_food_address(AddressTarget(target['city_code'],city_name,district['code'],district['name'],
                                                  city_name+' '+district['name']+' 广场','food'))
            step['address_query_attempts'].append(address);step['address']=address;run.save()
            if address['status']=='public_poi_not_found':
                step['status']='sample_public_poi_miss'
                state.update(status='sample_search_miss',reason='two_bounded_public_queries_no_results; store_not_searched',search_plan_exhausted=False)
                run.save();return
        if address['status']!='address_confirmed':raise ValueError('native_address_not_confirmed:'+str(address.get('reason')))
        try:
            context=native_flash_after_food(address['confirmation']['confirmation_id'],target['city_code'])
        except FlashAddressReadbackPending as pending:
            step['unknown_directory_evidence_id']=pending.capture_path.stem;run.save()
            context,search=search_restored_flash_address(address['confirmation']['confirmation_id'],target['city_code'],target['store'])
        else:
            search=collect_shop_search(context['city_context_id'],target['store'],page_limit=run.data.get('sample_search_page_limit',20),target_store_name=target['store'])
        state['flash_context']=context;run.save()
        step['search']=search;run.save()
        if search.get('status') in {'blocked','needs_review'}:raise ValueError('shop_search_stopped:'+str(search.get('reason')))
        restored=restore_specialist_search_view(context['city_context_id'],target['store'],scroll_limit=run.data.get('sample_search_page_limit',20),
            merchant_scope='beer_all_merchants',target_store_name=target['store'])
        step['restoration']=restored;run.save()
        if restored['status']=='specialist_visible':
            state['store_session']=open_visible_specialist(context['city_context_id'],target['store'],query=target['store'],
                                                          merchant_scope='beer_all_merchants')
            step['status']='store_entered';state['stage']='store_verified';run.save();return
        step['status']='searched_not_found';run.save()
        checked+=1
        if run.data.get('sample_limit') and checked>=run.data.get('sample_district_limit',1):
            state.update(status='sample_search_miss',reason='bounded_sample_point_no_exact_store; other districts unsearched',search_plan_exhausted=False)
            run.save();return
    # Do not claim missing stores are empty/closed or fully collected.
    state.update(status='not_found',reason='all_planned_city_district_searches_no_exact_branch',search_plan_exhausted=True)
    run.save()


def menu_scroll_moved(view,kind):
    before=view.get('before_viewport_anchors',{}).get(kind)
    after=view.get('viewport_anchors',{}).get(kind)
    if before is None or after is None:raise ValueError('menu_scroll_geometry_evidence_missing')
    return before!=after


def sample_category_priority(name):
    return 0 if '啤酒' in name else 1 if re.search(r'酒水|酒类',name) else 2


def prioritize_sample_sources(remaining, city_code, visible_names):
    """Exact visible names are queue hints only; normal entry checks still run."""
    names=set(visible_names)
    return sorted(remaining,key=lambda s: not (s['target']['city_code']==city_code and s['target']['store'] in names))


def collect_entered_store(run,state):
    target=state['target'];directory=run.store_directory(target['target_id'])
    direct_mode=run.data.get('active_collection_mode')=='direct_buy_default_v2'
    traversal=state.setdefault('traversal',{'categories':{},'current_category':None,'sidebar_end_verified':False})
    while True:
        assert_device_allowed(os.environ['ANDROID_UDID'])
        check_restart_request(run)
        if state.get('navigation_intent'):
            raise ValueError('interrupted_menu_navigation_requires_readback_review')
        view=navigate_menu(target['store'])
        current=traversal['current_category']
        if (run.data.get('sample_limit') and current is not None and sample_category_priority(current)>0
            and any(sample_category_priority(c)==0 and c not in traversal['categories'] for c in view['categories'])
            and all(p['status'] in {'complete','collected_with_gaps'} for p in state['products'].values())):
            traversal['current_category']=None;current=None;state.pop('current_product_key',None);run.save()
        if current is None:
            candidates=[c for c in view['categories'] if c not in traversal['categories'] or not traversal['categories'][c].get('end_verified')]
            if run.data.get('sample_limit'):candidates.sort(key=sample_category_priority)
            if not candidates:
                state['navigation_intent']={'kind':'sidebar_scroll','before_evidence_id':view['evidence_id']};run.save_checkpoint()
                after=navigate_menu(target['store'],scroll='categories')
                state.pop('navigation_intent',None)
                state.setdefault('menu_navigation_audit',[]).append(after);run.save_checkpoint()
                moved=menu_scroll_moved(after,'categories')
                if after['can_scroll_more'] is False and not moved:
                    # Include the last newly exposed categories before deciding
                    # the sidebar has been exhausted.
                    traversal['sidebar_end_verified']=True
                    traversal['sidebar_end_anchor']=after['viewport_anchors']['categories']
                    candidates=[c for c in after['categories'] if c not in traversal['categories']]
                    if not candidates:
                        if not traversal['categories']:
                            raise ValueError('no_menu_categories_verified')
                        state.update(categories_end_verified=True,menu_end_verified=all(
                            c.get('end_verified') for c in traversal['categories'].values()),
                            all_variants_verified=all(p['status']=='complete' for p in state['products'].values()),
                            all_variants_attempted=all(p['status'] in {'complete','collected_with_gaps'} for p in state['products'].values()))
                        if state['all_variants_verified']:run.complete_store(target['target_id'])
                        else:run.finish_store_pass(target['target_id'])
                        return
                if not candidates:
                    if not moved:raise ValueError('sidebar_scroll_no_progress')
                    continue
            current=candidates[0]
            state['navigation_intent']={'kind':'category','label':current};run.save_checkpoint()
            view=navigate_menu(target['store'],category=current)
            state.pop('navigation_intent',None)
            traversal['current_category']=current
            traversal['categories'][current]={'page':0,'end_verified':False,'heading_evidence_id':view['evidence_id'],
                                               'expected_signature':view['signature'],'page_signatures':{'0':view['signature']}}
            run.save()
        category=traversal['categories'][current]
        if view['signature']!=category['expected_signature']:
            # Fresh store entry can reorder recommendations. Only reconcile
            # page zero after a positive category-heading readback, retaining
            # all existing product work and prioritizing the unfinished item.
            if category['page']!=0:raise ValueError('current_category_view_changed')
            reconciled=navigate_menu(target['store'],category=current)
            unfinished=[p for p in state['products'].values() if p['category']==current
                        and (not direct_mode or p['page']==category['page'])
                        and p['status'] not in {'complete','collected_with_gaps'}]
            if any(p['menu_name_raw'] not in reconciled['signature'] for p in unfinished):
                raise ValueError('unfinished_product_not_visible_after_refresh')
            state.setdefault('view_reconciliations',[]).append({'category':current,'old_signature':category['expected_signature'],
                'new_signature':reconciled['signature'],'evidence_id':reconciled['evidence_id'],'retained_products':list(state['products'])})
            category['expected_signature']=reconciled['signature'];category.setdefault('page_signatures',{})['0']=reconciled['signature'];view=reconciled;run.save()
        beer_cards=[c for c in view['cards'] if c['beer_classification']=='beer']
        if run.data.get('sample_limit'):
            beer_cards.sort(key=lambda c:not bool(re.search(r'整箱|\*\s*(?:6|12|24)|[×xX]\s*(?:6|12|24)',c['product_name_raw'])))
        names=[c['product_name_raw'] for c in beer_cards]
        if len(set(names))!=len(names):raise ValueError('same_view_duplicate_product_identity_ambiguous')
        unfinished=state['products'].get(state.get('current_product_key'))
        if unfinished and unfinished['status'] not in {'complete','collected_with_gaps'}:
            if unfinished['menu_name_raw'] not in names:raise ValueError('unfinished_product_not_visible')
            beer_cards.sort(key=lambda c:0 if c['product_name_raw']==unfinished['menu_name_raw'] else 1)
        for index,card in enumerate(beer_cards):
            def same_product(p):
                canonical=p.get('canonical_name',p.get('enumeration',{}).get('dialog',{}).get('product_name_raw'))
                names={p['menu_name_raw']}
                if canonical:names.update({canonical,'0'+canonical})
                return card['product_name_raw'] in names
            existing=[k for k,p in state['products'].items() if (direct_mode or (p['category']==current and p['page']==category['page']))
                      and same_product(p)]
            if len(existing)>1:raise ValueError('same_page_product_identity_ambiguous')
            key=existing[0] if existing else hashlib.sha256(json.dumps([current,category['page'],card['product_name_raw']],ensure_ascii=False).encode()).hexdigest()
            product=state['products'].setdefault(key,{'menu_name_raw':card['product_name_raw'],'category':current,
                'page':category['page'],'menu_evidence_id':view['evidence_id'],'status':'pending','variants':[]})
            if product['status'] in {'complete','collected_with_gaps'}:continue
            state.update(stage='product_details',current_product_key=key);run.save()
            if direct_mode:
                from .direct_buy_ui import DirectBuyUI
                result=DirectBuyUI(directory,target,state['flash_context'],state['store_session']['entry_evidence_id'],
                                   run.directory/'direct_buy_default').inspect_twice(product['menu_name_raw'])
                product.update(status='complete' if result['status']=='verified_twice' else 'collected_with_gaps',
                    canonical_name=result['identity']['name'],direct_buy_status=result['status'],
                    direct_buy_checks=len(result['checks']),variants=[{'scope':'default_only',
                        'options':result['checks'][-1].get('default_options'),'status':result['status']}])
                run.save()
                print(json.dumps({'event':'direct_default_checked','store':target['store'],'name':result['identity']['name'],
                    'status':result['status'],'checks':len(result['checks'])},ensure_ascii=False),flush=True)
                if run.data.get('sample_bundle_directory'):
                    from .region_samples import export_sample_review
                    try:export_sample_review(run.data['sample_bundle_directory'])
                    except (OSError,ValueError) as error:
                        run.data['sample_review_export_warning']=str(error)
                limit=run.data.get('sample_limit')
                count=(run.data.get('observed_item_rows',0) if run.data.get('sample_limit_basis')=='observed_products'
                       else run.data.get('direct_verified_products',0))
                if limit and count>=limit:
                    raise SampleQuotaReached('requested_fresh_sample_quota_reached')
                continue
            ui=DetailItemUI(directory,target,state['flash_context'],state['store_session']['entry_evidence_id'])
            if not product.get('enumeration'):
                product['enumeration']=ui.execute(product['menu_name_raw'])
                groups=product['enumeration']['dialog']['groups']
                product['variants']=[{'options':dict(zip([g['name'] for g in groups],combo)),'status':'pending'}
                    for combo in itertools.product(*(g['options'] for g in groups))]
                run.save()
            for variant in product['variants']:
                if variant['status'] in {'complete','deferred_below_minimum'}:continue
                if reconcile_variant_checkpoint(run,state,product,variant):continue
                variant['status']='running';run.save()
                result=DetailItemUI(directory,target,state['flash_context'],state['store_session']['entry_evidence_id'],
                    allow_minimum_deferral=run.data.get('policy_rules',{}).get('below_minimum_null_continue',False)).execute(
                    product['menu_name_raw'],variant['options'])
                if result['status'] not in {'complete','deferred_below_minimum'}:raise ValueError('item_transaction_not_complete')
                ledger=ItemLedger(directory).read()
                variant.update(status=result['status'],item_transaction_id=ledger['item_transaction_id'],
                               identity=result['identity'],restored_evidence_id=ledger['restored_evidence'])
                run.save()
                print(json.dumps({'event':'item_recorded','status':variant['status'],'store':target['store'],
                    'name':result['identity']['name'],'options':variant['options'],
                    'complete_item_quotes':run.data['complete_item_quotes'],
                    'deferred_item_quotes':run.data.get('deferred_item_quotes',0)},ensure_ascii=False),flush=True)
            product['status']='collected_with_gaps' if any(v['status']=='deferred_below_minimum' for v in product['variants']) else 'complete';run.save()
        current_view=navigate_menu(target['store'])
        if current_view['signature']!=view['signature']:
            # Revealing an occluded current product can shift the viewport.
            # Consume newly exposed rows before any further page scroll.
            category['expected_signature']=current_view['signature']
            category.setdefault('page_signatures',{})[str(category['page'])]=current_view['signature']
            state.setdefault('viewport_reveals',[]).append({'category':current,'page':category['page'],'evidence_id':current_view['evidence_id']})
            run.save();continue
        # A page is not left until every beer and every enumerated option on it
        # has a durable complete transaction and a restored empty baseline.
        state['navigation_intent']={'kind':'product_scroll','before_evidence_id':view['evidence_id']};run.save_checkpoint()
        after=navigate_menu(target['store'],scroll='products')
        state.pop('navigation_intent',None)
        state.setdefault('menu_navigation_audit',[]).append(after)
        if after['can_scroll_more'] is False:
            # A final scroll can expose a new bottom viewport. Process it once
            # before accepting the native end report.
            if after['signature']!=view['signature'] or menu_scroll_moved(after,'products'):
                category.update(page=category['page']+1,expected_signature=after['signature'],native_end_reported=True)
            else:
                category.update(end_verified=True,end_evidence_id=after['evidence_id'])
                category['end_viewport_anchor']=after['viewport_anchors']['products']
                traversal['current_category']=None
        else:
            if not menu_scroll_moved(after,'products'):raise ValueError('product_scroll_no_progress')
            category.update(page=category['page']+1,expected_signature=after['signature'])
        category.setdefault('page_signatures',{})[str(category['page'])]=category['expected_signature']
        run.save()


def queue_direct_rechecks(run):
    """Revisit only unresolved products; preserve successful identities."""
    if run.data.get('active_collection_mode')!='direct_buy_default_v2':return
    for state in run.data['states']:
        if state['status']!='visited_with_gaps':continue
        state['recheck_round']=state.get('recheck_round',0)+1
        for product in state['products'].values():
            if product['status']=='collected_with_gaps':product['status']='pending'
        state.update(status='pending',traversal={'categories':{},'current_category':None,'sidebar_end_verified':False},
                     menu_end_verified=False,categories_end_verified=False,all_variants_attempted=False)
        state.pop('current_product_key',None)
    run.save()


def run_region_details(directory):
    assert_collection_enabled()
    run=DetailRegionRun(directory);device=os.environ['ANDROID_UDID']
    mutex='detail-region-'+hashlib.sha256(str(run.directory.resolve()).encode()).hexdigest()
    with device_lock(mutex),reuse_device_session():
        run.data.update(worker_pid=os.getpid(),auto_running=True,worker_started_at=now());run.save()
        try:
            assert_device_allowed(device)
            recovered_product_open=False
            intent_path=run.directory/'direct_buy_default'/'ui_intent.json'
            if intent_path.exists() and json.loads(intent_path.read_text(encoding='utf-8')).get('status')=='opening_product':
                from .direct_buy_ui import DirectBuyUI
                state=run.state(run.data['current_target_id'])
                DirectBuyUI(run.store_directory(state['target']['target_id']),state['target'],state['flash_context'],
                    state['store_session']['entry_evidence_id'],intent_path.parent).recover_interrupted_product_open()
                recovered_product_open=True
            assert_no_dirty_transactions(run)
            if run.data.get('requested_strategy',{}).get('entry')=='立即购买' and run.data.get('active_collection_mode')!='direct_buy_default_v2':
                archive=run.directory/'legacy_cart_phase.json'
                from .detail_region import atomic_json
                atomic_json(archive,{'mode':'cart_all_variants','states':run.data['states'],'counts':run.data.get('counts')})
                for state in run.data['states']:
                    state.update(products={},traversal={'categories':{},'current_category':None,'sidebar_end_verified':False},
                                 menu_end_verified=False,categories_end_verified=False,all_variants_verified=False,
                                 all_variants_attempted=False,status='pending',reason=None)
                    state.pop('navigation_intent',None);state.pop('current_product_key',None)
                run.data.update(active_collection_mode='direct_buy_default_v2',mode_changed_at=now(),status='prepared')
                run.save()
            requeue_weak_menu_ends(run)
            if run.data.get('sample_limit') and run.data.get('activity_list_parser_revision')!=1:
                for state in run.data['states']:
                    changed=False
                    for product in state.get('products',{}).values():
                        if product['status']=='collected_with_gaps':product['status']='pending';changed=True
                    if changed:
                        state['status']='needs_review';state.pop('current_product_key',None)
                run.data['activity_list_parser_revision']=1;run.save()
            current=run.data.get('current_target_id')
            if run.data.get('active_collection_mode')=='direct_buy_default_v2':
                # One bounded retry round per invocation. Completed products
                # survive traversal resets; pending ones are rechecked, never
                # silently accepted or hammered in an infinite UI loop.
                queue_direct_rechecks(run)
            ordered=sorted(run.data['states'],key=lambda s:0 if s['target']['target_id']==current else 1)
            while ordered:
                state=ordered.pop(0)
                if state['status'] in {'complete','not_found','visited_with_gaps','sample_checked_partial_menu'}:continue
                if run.data.get('sample_limit') and state['status']=='sample_search_miss':continue
                assert_device_allowed(device)
                replay_on_resume=(recovered_product_open or state['status'] in {'needs_review','ready_to_resume'} or bool(state.get('navigation_intent'))
                                  or state.get('reason')=='ValueError:current_category_view_changed')
                run.activate(state['target']['target_id'])
                # Native location context is refreshed before re-entering any
                # store. A blocked/dirty transaction never reaches this point.
                if not entered_context_fresh(state,device):
                    if state.get('traversal',{}).get('current_category') is not None:
                        refresh_entered_store(run,state)
                    else:prepare_store(run,state)
                elif replay_on_resume and run.data.get('active_collection_mode')=='direct_buy_default_v2':
                    replay_direct_category(run,state,'verified_empty_menu_resume')
                recovered_product_open=False
                if state['status'] in {'not_found','sample_search_miss'}:
                    if run.data.get('sample_limit') and state.get('flash_context'):
                        context=state['flash_context']
                        discoveries=rows('SELECT shop_name_raw FROM flash_shop_discoveries WHERE city_context_id=?',
                                         (context['city_context_id'],))
                        ordered=prioritize_sample_sources(ordered,state['target']['city_code'],[r['shop_name_raw'] for r in discoveries])
                    continue
                while True:
                    try:
                        collect_entered_store(run,state);break
                    except ValueError as error:
                        if str(error)!='fresh_context_refresh_required':raise
                        refresh_entered_store(run,state)
            run.data['status']='complete' if run.data['all_region_complete'] else 'pass_finished_with_gaps'
        except SampleQuotaReached as error:
            run.data.update(status='sample_complete',reason=str(error))
            if run.data.get('current_target_id'):
                run.state(run.data['current_target_id'])['status']='sample_checked_partial_menu'
        except CollectorRestartRequested as error:
            run.data.update(status='ready_to_resume',reason=str(error))
            if run.data.get('current_target_id'):
                run.state(run.data['current_target_id']).update(status='ready_to_resume',reason=str(error))
        except Exception as error:
            gate_error=None
            try:assert_device_allowed(device)
            except RuntimeError as gate:gate_error=str(gate)
            run.data.update(status='blocked' if gate_error else 'needs_review',reason=gate_error or type(error).__name__+':'+str(error))
            if run.data.get('current_target_id'):
                run.state(run.data['current_target_id']).update(status=run.data['status'],reason=run.data['reason'])
        finally:
            run.data.update(auto_running=False,worker_pid=None,worker_finished_at=now());run.save()
    return run.data
