"""Explicit one-task executor. Each adapter owns the cross-process device lock."""
import json
import os
from .collection_queue import claim, finish, checkpoint
from .device_gate import assert_device_allowed
from .store import rows
from .collection_control import assert_collection_enabled
from .targeted_policy import validate_targeted_policy


def dispatch(task):
    payload=json.loads(task['payload_json'])
    def guard():checkpoint(task['id'],task['lease_token'],{'state':'before_ui_action','requires_current_page_validation':True})
    if task['kind']=='native_address':
        from .live_address import run_food_address
        from .location_navigation import AddressTarget
        result=rows('''SELECT t.*,c.name city_name,a.name district_name FROM sampling_targets t
                       JOIN areas c ON c.code=t.city_code JOIN areas a ON a.code=t.district_code WHERE t.id=?''',
                    (payload['target_id'],))
        if not result:raise ValueError('unknown_sampling_target')
        target=result[0]
        return run_food_address(AddressTarget(target['city_code'],target['city_name'],target['district_code'],
                                target['district_name'],target['query_text'],task['channel']),action_guard=guard)
    if task['kind']=='food_directory':
        from .live_food_discovery import run_food_discovery
        return run_food_discovery(payload['confirmation_id'],payload.get('page_limit',3),action_guard=guard)
    if task['kind']=='food_menu':
        from .merchant_focus import classify_merchant
        shops=rows('SELECT name FROM shops WHERE id=?',(payload['shop_id'],))
        if shops and not classify_merchant(shops[0]['name'])['include_candidate']:
            return {'status':'needs_review','reason':'outside_alcohol_retail_focus','actions':0}
        from .live_menu import run_food_menu
        return run_food_menu(payload['shop_id'],payload['confirmation_id'],payload.get('page_limit',10),payload.get('action_limit',30),action_guard=guard)
    raise ValueError('unsupported_collection_task')


def run_collection_once():
    assert_collection_enabled()
    validate_targeted_policy()
    device=os.environ['ANDROID_UDID']
    assert_device_allowed(device)
    task=claim(device)
    if task is None:return {'status':'idle','auto_running':False}
    try:
        checkpoint(task['id'],task['lease_token'],{'state':'preflight','requires_current_page_validation':True})
        result=dispatch(task)
        checkpoint(task['id'],task['lease_token'],{k:result[k] for k in
                   ('session_id','last_evidence_id','categories_seen','category_pages','evidence_ids','price_ids') if k in result})
        raw=result.get('status','needs_review')
        status=({'address_confirmed':'complete','partial_unverified_end':'partial'}.get(raw,raw))
        if status not in {'complete','partial','needs_review','blocked'}:status='needs_review'
    except Exception as ex:
        try:
            assert_device_allowed(device)
            status='needs_review'
        except RuntimeError:
            status='blocked'
        result={'status':status,'reason':type(ex).__name__,'auto_retry':False}
    try:
        finish(task['id'],task['lease_token'],status,result)
    except ValueError:
        from .collection_queue import recover_expired
        recover_expired(device)
        return {'task_id':task['id'],'status':'needs_review','reason':'task_lease_lost','auto_retry':False}
    return {'task_id':task['id'],'status':status,'result':result,'auto_running':False}
