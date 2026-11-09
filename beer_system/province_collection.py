"""Bounded native-address -> directory batches with durable, explicit gaps.

No retries, no GPS changes, no automatic resumption of blocked work. Menu
backlog reflects observed visits, never treats an address success as a full menu.
"""
import json
import os
from uuid import uuid4
from .store import connect,rows,digest,now
from .sampling import seed_sampling_plan
from .location_navigation import AddressTarget
from .device_gate import assert_device_allowed,gate_path
from .collection_control import assert_collection_enabled
from .targeted_policy import validate_targeted_policy


def sync_menu_backlog():
    candidates=rows("""SELECT DISTINCT s.id shop_id,s.channel,d.location_id,
                       (SELECT lc.id FROM location_channel_confirmations lc WHERE lc.location_id=d.location_id
                        AND lc.channel=s.channel ORDER BY lc.observed_at DESC,lc.id DESC LIMIT 1) confirmation_id,
                       (SELECT o.name_status FROM shop_ui_observations o WHERE o.shop_id=s.id AND o.location_id=d.location_id
                        ORDER BY o.observed_at DESC,o.id DESC LIMIT 1) name_status,
                       (SELECT v.menu_status FROM shop_visits v WHERE v.shop_id=s.id AND v.location_id=d.location_id
                        ORDER BY v.checked_at DESC,v.id DESC LIMIT 1) menu_status
                       FROM shops s JOIN discoveries d ON d.shop_id=s.id
                       JOIN locations l ON l.id=d.location_id
                       WHERE s.origin='live_ui' AND d.origin='live_ui' AND l.source='live_ui'""")
    with connect() as db:
        for item in candidates:
            if not item['confirmation_id']:continue
            state='partial' if item['menu_status']=='partial_unverified_end' else 'pending'
            reason='all_categories_and_variants_unverified'
            if item['menu_status']=='complete':state='complete';reason=None
            elif item['name_status']!='observed':state='needs_review';reason='shop_identity_or_full_name_unverified'
            db.execute("""INSERT INTO menu_collection_backlog VALUES(?,?,?,?,?,?,?,?)
                          ON CONFLICT(shop_id,location_id,channel) DO UPDATE SET
                          confirmation_id=excluded.confirmation_id,status=excluded.status,
                          reason=excluded.reason,updated_at=excluded.updated_at""",
                       (digest('menu-backlog',item['shop_id'],item['location_id'],item['channel']),item['shop_id'],
                        item['location_id'],item['channel'],item['confirmation_id'],state,reason,now()))
    return backlog_summary()


def backlog_summary():
    return {'states':rows('SELECT channel,status,count(*) count FROM menu_collection_backlog GROUP BY channel,status'),
            'full_platform_shop_count':None,'auto_running':False}


def plan_targets(city_code=None,channel='food',limit=1):
    if channel not in {'food','flash'} or not 1<=limit<=5:raise ValueError('invalid_batch_scope_or_limit')
    if city_code and not rows("SELECT 1 FROM areas WHERE code=? AND level='city' AND parent_code='510000'",(city_code,)):
        raise ValueError('unknown_sichuan_city')
    seed_sampling_plan()
    args=[channel];where="r.channel=? AND r.status='planned' AND t.slot='commercial'"
    if city_code:where+=' AND t.city_code=?';args.append(city_code)
    return rows("""SELECT t.*,c.name city_name,a.name district_name FROM sampling_targets t
                   JOIN sampling_runs r ON r.target_id=t.id JOIN areas c ON c.code=t.city_code
                   JOIN areas a ON a.code=t.district_code WHERE """+where+' ORDER BY t.city_code,t.district_code LIMIT ?',args+[limit])


def record_step(batch,target,stage,result):
    with connect() as db:
        db.execute('INSERT INTO province_collection_steps(batch_id,target_id,stage,status,result_json,observed_at) VALUES(?,?,?,?,?,?)',
                   (batch,target,stage,result.get('status','needs_review'),json.dumps(result,ensure_ascii=False),now()))


def collect_province(city_code=None,channel='food',limit=1,*,execute=False):
    targets=plan_targets(city_code,channel,limit)
    if not execute:return {'execute':False,'targets':targets,'auto_running':False,'menus_completed':0}
    assert_collection_enabled()
    validate_targeted_policy({'max_pages_per_target': 3})
    if channel!='food':return {'status':'needs_review','reason':'flash_native_adapter_unverified','actions':0}
    udid=os.environ.get('ANDROID_UDID')
    if not udid:raise ValueError('configured_device_required')
    assert_device_allowed(udid)
    from .live_address import run_food_address
    from .live_food_discovery import run_food_discovery
    batch=uuid4().hex
    with connect() as db:
        db.execute('INSERT INTO province_collection_batches VALUES(?,?,?,?,?,?)',(batch,city_code,channel,'running',now(),now()))
    state='partial';processed=0
    for target in targets:
        stage='native_address'
        try:
            assert_device_allowed(udid)
            result=run_food_address(AddressTarget(target['city_code'],target['city_name'],target['district_code'],
                                                 target['district_name'],target['query_text'],channel))
            record_step(batch,target['id'],stage,result)
            if result.get('status')!='address_confirmed':state=result.get('status','needs_review');break
            receipt=result.get('confirmation',{})
            if not receipt.get('confirmation_id'):state='needs_review';break
            stage='shop_directory'
            directory=run_food_discovery(receipt['confirmation_id'],limit=3)
            record_step(batch,target['id'],stage,directory)
            sync_menu_backlog();processed+=1
            if directory.get('status')!='partial_unverified_end':state=directory.get('status','needs_review');break
        except Exception as ex:
            stopped=gate_path(udid).exists() and json.loads(gate_path(udid).read_text(encoding='utf-8')).get('status')=='blocked'
            state='blocked' if stopped else 'needs_review'
            record_step(batch,target['id'],stage,{'status':state,'reason':type(ex).__name__,'auto_retry':False})
            break
    with connect() as db:
        db.execute('UPDATE province_collection_batches SET status=?,updated_at=? WHERE id=?',(state,now(),batch))
    return {'batch_id':batch,'status':state,'targets_processed':processed,'menus_completed':0,
            'steps':rows('SELECT * FROM province_collection_steps WHERE batch_id=? ORDER BY id',(batch,)),
            'auto_retry':False,'province_complete':False}
