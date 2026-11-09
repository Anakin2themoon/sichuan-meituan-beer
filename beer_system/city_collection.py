"""Sichuan city planning and durable district-by-district alcohol collection."""
import json
import os
from pathlib import Path
from typing import Any
from uuid import uuid4
from .store import rows,connect,now
from .location_navigation import AddressTarget
from .live_address import run_food_address
from .chengdu_collection import navigate,route_to_food
from .flash_alcohol import collect_visible_flash
from .flash_shops import collect_shop_search
from .flash_menu_batch import collect_visible_shop_menus
from .native_flash import open_public_service,native_flash_after_food
from .device_gate import assert_device_allowed
from .collection_control import assert_collection_enabled
from .targeted_policy import validate_targeted_policy


def city_plan():
    cities=rows('''SELECT c.code,c.name,count(a.code) district_count FROM areas c
            LEFT JOIN areas a ON a.parent_code=c.code AND a.level='district'
            WHERE c.parent_code='510000' AND c.level='city' GROUP BY c.code,c.name ORDER BY c.code''')
    for city in cities:
        city['sampled_district_count']=rows('''SELECT count(DISTINCT l.district_code) n FROM flash_city_contexts c
             JOIN locations l ON l.label=c.location_label AND l.city_code=c.city_code WHERE c.city_code=?''',(city['code'],))[0]['n']
        latest=rows('SELECT id,status,updated_at FROM city_collection_runs WHERE city_code=? ORDER BY started_at DESC LIMIT 1',(city['code'],))
        city['last_run']=latest[0] if latest else None
    return {'province':'四川省','dictionary_version':'2025-12-31 project dataset','cities':cities,
        'auto_running':False,'coverage_complete':False}


def district_targets(city_code='510100',limit=20,include_covered=False,*,require_shop_search=False,require_menu=False,require_native_source=False):
    if not 1<=limit<=20:raise ValueError('district_limit_requires_1_to_20')
    city=rows("SELECT code,name FROM areas WHERE code=? AND parent_code='510000' AND level='city'",(city_code,))
    if not city:raise ValueError('unknown_sichuan_city')
    scope=" AND c.region_basis='native_food_flash_address_chain'" if require_native_source else ''
    covered={r['district_code'] for r in rows('''SELECT DISTINCT l.district_code FROM flash_city_contexts c
        JOIN locations l ON l.label=c.location_label AND l.city_code=c.city_code WHERE c.city_code=?'''+scope,(city_code,))}
    searched={r['district_code'] for r in rows('''SELECT DISTINCT l.district_code FROM flash_city_contexts c
        JOIN locations l ON l.label=c.location_label AND l.city_code=c.city_code
        JOIN flash_shop_discoveries d ON d.city_context_id=c.id WHERE c.city_code=?'''+scope,(city_code,))}
    menus={r['district_code'] for r in rows('''SELECT DISTINCT l.district_code FROM flash_city_contexts c
        JOIN locations l ON l.label=c.location_label AND l.city_code=c.city_code
        JOIN flash_shop_discoveries d ON d.city_context_id=c.id
        JOIN flash_store_sessions s ON s.discovery_id=d.id
        JOIN flash_store_products p ON p.session_id=s.id WHERE c.city_code=?'''+scope,(city_code,))}
    skippable=menus if require_menu else searched if require_shop_search else covered
    districts=rows("SELECT code,name FROM areas WHERE parent_code=? AND level='district' ORDER BY code",(city_code,))
    return [{**d,'city_code':city_code,'city_name':city[0]['name'],'previous_city_readback':d['code'] in covered,
             'previous_shop_search':d['code'] in searched,
             'previous_menu_observation':d['code'] in menus,'native_source_required':require_native_source,
             'query':city[0]['name']+' '+d['name']+' 商场'} for d in districts if include_covered or d['code'] not in skippable][:limit]


def collect_city(city_code='510100',*,limit=20,page_limit=12,include_covered=False,execute=False,output:Path|None=None,product_scope='beer',
                 menu_shop_limit=0,menu_page_limit=30,native_service_chain=False,merchant_scope='specialist',shop_query='酒行',only_district_codes=None,target_store_name=None):
    if product_scope not in ('beer','all'):raise ValueError('invalid_product_scope')
    if merchant_scope not in ('specialist','beer_all_merchants') or not shop_query.strip():raise ValueError('invalid_merchant_search_scope')
    if not 0<=menu_shop_limit<=3 or not 1<=menu_page_limit<=60:raise ValueError('invalid_city_menu_limits')
    search_shops=product_scope=='all' or merchant_scope=='beer_all_merchants'
    targets=district_targets(city_code,limit,include_covered,require_shop_search=search_shops,
                             require_menu=search_shops and menu_shop_limit>0,require_native_source=native_service_chain)
    if only_district_codes is not None:
        known={r['code'] for r in rows("SELECT code FROM areas WHERE parent_code=? AND level='district'",(city_code,))}
        if not set(only_district_codes)<=known:raise ValueError('district_codes_outside_requested_city')
        targets=[t for t in targets if t['code'] in set(only_district_codes)]
    if not execute:return {'execute':False,'targets':targets,'auto_running':False,'coverage_complete':False}
    assert_collection_enabled()
    policy = validate_targeted_policy({"max_pages_per_target": page_limit})
    if not 1<=page_limit<=20:raise ValueError('page_limit_requires_1_to_20')
    device=os.environ['ANDROID_UDID'];assert_device_allowed(device)
    run=uuid4().hex;config={'device_id':device,'page_limit':page_limit,'limit':limit,'include_covered':include_covered,'product_scope':product_scope,
                          'menu_shop_limit':menu_shop_limit,'menu_page_limit':menu_page_limit,'native_service_chain':native_service_chain,
                          'merchant_scope':merchant_scope,'shop_query':shop_query,
                          'targeted_policy':policy.as_dict()}
    with connect() as db:db.execute('INSERT INTO city_collection_runs VALUES(?,?,\'running\',?,?,?)',
                                   (run,city_code,now(),now(),json.dumps(config)))
    progress:dict[str,Any]={'run_id':run,'city_code':city_code,'status':'running','auto_running':True,
                           'targets':targets,'steps':[],'coverage_complete':False,'auto_retry':False}
    failures=0
    def save(step=None):
        with connect() as db:
            db.execute('UPDATE city_collection_runs SET status=?,updated_at=? WHERE id=?',(progress['status'],now(),run))
            if step is not None:
                db.execute('''INSERT INTO city_collection_steps(run_id,district_code,status,stage,result_json,updated_at)
                    VALUES(?,?,?,?,?,?) ON CONFLICT(run_id,district_code) DO UPDATE SET status=excluded.status,
                    stage=excluded.stage,result_json=excluded.result_json,updated_at=excluded.updated_at''',
                    (run,step['district_code'],step['status'],step['stage'],json.dumps(step,ensure_ascii=False),now()))
        if output:
            output.parent.mkdir(parents=True,exist_ok=True);tmp=output.with_suffix(output.suffix+'.tmp')
            tmp.write_text(json.dumps(progress,ensure_ascii=False,indent=2),encoding='utf-8');tmp.replace(output)
    save()
    for target in targets:
        step={'district_code':target['code'],'district_name':target['name'],'stage':'native_address','status':'running'}
        progress['steps'].append(step);save(step)
        try:
            assert_device_allowed(device)
            if native_service_chain:open_public_service('food')
            else:route_to_food()
            result=run_food_address(AddressTarget(city_code,target['city_name'],target['code'],target['name'],target['query'],'food'))
            step['address']=result
            if result['status']!='address_confirmed':
                step['status']=result['status'];step['reason']=result.get('reason');failures+=1;save(step)
                if step['status']=='blocked':progress['status']='blocked';break
                if result.get('reason') in {'unexpected_package','unobserved_app_version'}:
                    progress['status']='needs_review';progress['reason']='device_context_requires_review';break
                if result.get('trace') and result['trace'][-1].get('state')=='select_city_before':
                    progress['status']='needs_review';progress['reason']='city_selection_unresolved';break
                if failures>=3:progress['status']='needs_review';progress['reason']='three_consecutive_region_failures';break
                continue
            step['stage']='flash_city_readback';save(step)
            binding=(native_flash_after_food(result['confirmation']['confirmation_id'],city_code) if native_service_chain
                     else navigate('flash',city_code=city_code));step['binding']=binding
            if binding['location_label']!=result['candidate']['label']:raise ValueError('selected_point_changed_before_flash')
            step['stage']='alcohol_directory';save(step)
            if not binding.get('category_available',True):
                if not search_shops:raise ValueError('specialist_category_not_available')
                collected={'status':'partial','reason':'specialist_category_not_available','pages':0,'product_catalogue_complete':False}
            else:
                collected=(collect_visible_flash(binding['city_context_id'],page_limit,subcategory=None) if product_scope=='all' and merchant_scope=='specialist'
                           else collect_visible_flash(binding['city_context_id'],page_limit))
            step['collection']=collected
            step['status']=collected['status'];step['reason']=collected.get('reason');save(step)
            if collected['status']=='blocked':progress['status']='blocked';break
            if search_shops and collected['status'] in {'partial','needs_review'}:
                step['stage']='liquor_shop_search';step['status']='running';save(step)
                step['shop_search_binding']=binding;save(step)
                shops=collect_shop_search(binding['city_context_id'],shop_query,page_limit=min(page_limit,10))
                step['shop_search']=shops;step['status']=shops['status'];step['reason']=shops.get('reason');save(step)
                if shops['status']=='blocked':progress['status']='blocked';break
                if menu_shop_limit and shops['status']=='partial' and shops.get('evidence_ids'):
                    step['stage']='visible_shop_menus';step['status']='running';save(step)
                    menu_output=output.with_name(output.stem+'-'+target['code']+'.menus.json') if output else None
                    scope_kwargs={'merchant_scope':merchant_scope} if merchant_scope!='specialist' else {}
                    if target_store_name is not None:scope_kwargs['target_store_name']=target_store_name
                    menus=collect_visible_shop_menus(binding['city_context_id'],shops,shop_limit=menu_shop_limit,
                        page_limit=menu_page_limit,output=menu_output,**scope_kwargs)
                    step['shop_menus']=menus;step['status']=menus['status'];step['reason']=menus.get('reason','menu_batch_partial');save(step)
                    if menus['status']=='blocked':progress['status']='blocked';break
                    if menus['status']!='partial':
                        progress.update(status='needs_review',reason='device_context_requires_review');break
            failures=0 if step['status']=='partial' else failures+1
            if failures>=3:progress['status']='needs_review';progress['reason']='three_consecutive_region_failures';break
        except Exception as error:
            try:assert_device_allowed(device);status='needs_review'
            except RuntimeError:status='blocked'
            step['status']=status;step['reason']=getattr(error,'reason',str(error) if isinstance(error,ValueError) else type(error).__name__)
            save(step);failures+=1
            if status=='blocked':progress['status']='blocked';break
            if step['reason'] in {'unexpected_package','unobserved_app_version','known_main_launch_failed'}:
                progress['status']='needs_review';progress['reason']='device_context_requires_review';break
            if failures>=3:progress['status']='needs_review';progress['reason']='three_consecutive_region_failures';break
    if progress['status']=='running':
        progress['status']=('needs_review' if progress['steps'] and
            not any(s['status']=='partial' for s in progress['steps']) else 'partial')
    progress['auto_running']=False;save()
    return progress
