"""Shared county sweep before consuming every supplied merchant target.

The shared sweep is not merchant completion: every unresolved source row stays
in the subsequent exact-name registry queue. Gates stop both phases globally.
"""
import argparse
import json
import os
import re
import time
from pathlib import Path

from .city_collection import collect_city
from .device_gate import assert_device_allowed
from .collection_control import assert_collection_enabled
from .targeted_policy import validate_targeted_policy
from .device_lock import device_lock
from .full_collection_snapshot import checkpoint
from .region_collection import load_targets, collect_region, failure_kind, write_csv
from .settings import ROOT
from .store import now


def county_tasks(targets):
    """One shared task per county, interleave cities instead of repeating per shop."""
    import csv
    cities = {t['city_code'] for t in targets if t['city_code']}
    with (ROOT/'config/sichuan_183_counties_2025.csv').open(encoding='utf-8-sig',newline='') as f:
        rows = [r for r in csv.DictReader(f) if r['city_code'] in cities]
    grouped = {city: sorted([r for r in rows if r['city_code']==city],key=lambda r:r['code']) for city in sorted(cities)}
    return [dict(city_code=city, district_code=grouped[city][index]['code'],
                 district_name=grouped[city][index]['name'], status='pending', attempts=0)
            for index in range(max((len(v) for v in grouped.values()),default=0))
            for city in grouped if index < len(grouped[city])]


def atomic_json(path, value):
    temporary=path.with_suffix('.tmp')
    temporary.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')
    temporary.replace(path)


def coverage_checkpoints(directory, run):
    """Derived tables reflect the manifest, never stale worker liveness or SKU completion."""
    stores=[]
    for state in run['states']:
        target=state['target']
        stores.append({**target,'status':state['status'],'attempts':state.get('attempts',0),
            'reason':state.get('reason'),'batch_status':run['status'],
            'global_block_reason':run.get('reason') if run['status']=='blocked' else None,
            'full_menu_and_variants_verified':False})
    store_fields=['target_id','region','province','city','store','source_store_id','status','attempts','reason',
                  'batch_status','global_block_reason','full_menu_and_variants_verified']
    errors=[]
    legacy={}
    if (Path(directory)/'before-shared-county-scheduler.json').exists():
        for path in Path(directory).glob('store-*.json'):
            if not re.fullmatch(r'store-\d+-\d+\.json',path.name):continue
            try:
                report=json.loads(path.read_text(encoding='utf-8'))
                for step in report.get('steps',[]):
                    legacy.setdefault((report.get('city_code'),step.get('district_code')),[]).append(step)
            except (OSError,ValueError) as error:
                errors.append(dict(file=path.name,error_type=type(error).__name__,reason=str(error)))
    counties=[]
    for task in run.get('county_tasks',[]):
        previous=[a for a in run.get('county_attempts',[]) if a['district_code']==task['district_code']]
        shared_steps=[s for a in previous for s in a.get('result',{}).get('steps',[])]
        steps=shared_steps+legacy.get((task['city_code'],task['district_code']),[])
        sessions={}
        for step in steps:
            for menu_step in step.get('shop_menus',{}).get('steps',[]):
                session=menu_step.get('entry',{}).get('session_id')
                if session:sessions[session]=max(sessions.get(session,0),menu_step.get('menu',{}).get('pages',0))
        counties.append({**task,'batch_status':run['status'],
            'global_block_reason':run.get('reason') if run['status']=='blocked' else None,
            'address_confirmation_observed':any(s.get('address',{}).get('status')=='address_confirmed' for s in steps),
            'shop_search_observed':any(s.get('shop_search',{}).get('evidence_ids') for s in steps),
            'shared_beer_search_observed':any(s.get('shop_search',{}).get('evidence_ids')
                and s.get('shop_search',{}).get('query')=='啤酒' for s in shared_steps),
            'menu_sessions_observed':len(sessions),'menu_pages_observed':sum(sessions.values()),
            'full_county_coverage_verified':False})
    county_fields=['city_code','district_code','district_name','status','attempts','reason','batch_status',
        'global_block_reason','address_confirmation_observed','shop_search_observed','menu_sessions_observed',
        'shared_beer_search_observed','menu_pages_observed','full_county_coverage_verified']
    # An Excel-held derived CSV must not invalidate the durable JSON or stop a healthy device worker.
    for name,fields,records in [('门店覆盖进度.csv',store_fields,stores),
                                ('待补采门店.csv',store_fields,stores),
                                ('区县覆盖进度.csv',county_fields,counties)]:
        try:write_csv(Path(directory)/name,fields,records)
        except OSError as error:errors.append(dict(file=name,error_type=type(error).__name__,reason=str(error)))
    return errors


def create_full_run(directory, workbook):
    """A new full-scope plan; no UI, no reinterpretation of a previous run."""
    directory=Path(directory).resolve()
    root=(ROOT/'result').resolve()
    if directory==root or root not in directory.parents:
        raise ValueError('full_run_must_remain_under_project_result')
    targets=load_targets(workbook)
    run=dict(schema_version=4,data_schema_version=3,status='planned',
        scheduler='shared_counties_then_all_registry_targets',phase='county_discovery',
        started_at=now(),scheduled_stores=len(targets),coverage_complete=False,all_store_products_verified=False,
        config=dict(source_sha256=targets[0]['source_sha256'],all_regions=True,region=None,province=None,city=None,
                    store_limit=None,store_offset=0,district_limit=20,page_limit=10,menu_page_limit=60,
                    retry_rounds=3,retry_delay=15),
        states=[dict(target=t,status='pending' if t['status']=='pending' else 'input_review',attempts=0,reason='') for t in targets],
        county_tasks=county_tasks(targets),county_attempts=[],registry_child_runs={})
    directory.mkdir(parents=True,exist_ok=False)
    atomic_json(directory/'run.json',run)
    return run


def process_is_live(pid):
    """Query without signals; os.kill(pid, 0) must NOT be used on Windows."""
    if not isinstance(pid,int) or pid <= 0:return False
    if os.name=='nt':
        import ctypes
        from ctypes import wintypes
        kernel=ctypes.WinDLL('kernel32',use_last_error=True)
        kernel.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD]
        kernel.OpenProcess.restype=wintypes.HANDLE
        kernel.GetExitCodeProcess.argtypes=[wintypes.HANDLE,ctypes.POINTER(wintypes.DWORD)]
        kernel.GetExitCodeProcess.restype=wintypes.BOOL
        kernel.CloseHandle.argtypes=[wintypes.HANDLE]
        handle=kernel.OpenProcess(0x1000,False,pid)
        if not handle:return ctypes.get_last_error()==5
        try:
            status=wintypes.DWORD()
            return not kernel.GetExitCodeProcess(handle,ctypes.byref(status)) or status.value==259
        finally:kernel.CloseHandle(handle)
    try:os.kill(pid,0);return True
    except ProcessLookupError:return False
    except PermissionError:return True


def execute(directory, workbook, *, adopt_v3=False):
    with device_lock('full-workbook-run:'+str(Path(directory).resolve())):
        return _execute(directory,workbook,adopt_v3=adopt_v3)


def _execute(directory, workbook, *, adopt_v3=False):
    assert_collection_enabled()
    validate_targeted_policy({'max_pages_per_target': 20})
    directory=Path(directory).resolve()
    root=(ROOT/'result').resolve()
    if directory == root or root not in directory.parents:
        raise ValueError('full_run_must_remain_under_project_result')
    run_path=directory/'run.json'
    run=json.loads(run_path.read_text(encoding='utf-8'))
    if run.get('status')=='running' and run.get('worker_pid')!=os.getpid() and process_is_live(run.get('worker_pid')):
        raise ValueError('full_worker_is_still_running_do_not_start_duplicate')
    targets=load_targets(workbook)
    if targets[0]['source_sha256'] != run['config']['source_sha256']:
        raise ValueError('full_run_source_hash_changed')
    if not run['config'].get('all_regions') or run['scheduled_stores'] != len(targets):
        raise ValueError('full_workbook_requires_all_regions_and_all_source_rows')
    if run.get('schema_version') == 3:
        if not adopt_v3 or run['status'] != 'interrupted_for_shared_county_scheduler':
            raise ValueError('stop_and_record_v3_worker_before_explicit_adoption')
        backup=directory/'before-shared-county-scheduler.json'
        if backup.exists():
            raise ValueError('adoption_backup_already_exists')
        atomic_json(backup, run)
        run.update(schema_version=4, scheduler='shared_counties_then_all_registry_targets',
                   data_schema_version=3,
                   phase='county_discovery', county_tasks=county_tasks(targets), county_attempts=[],
                   registry_child_runs={}, strategy_changed_at=now())
        for state in run['states']:
            if state['status']=='running':
                state.update(status='pending',reason='incomplete_target_preserved_for_registry_phase')
    elif run.get('schema_version') != 4:
        raise ValueError('unsupported_full_workbook_schema')
    device=os.environ['ANDROID_UDID']
    run.update(status='running', auto_running=True, worker_pid=os.getpid())
    run.pop('reason',None)

    def save():
        run['checkpoint_at']=now()
        run['counties_visited']=sum(t['status']=='visited_partial' for t in run['county_tasks'])
        run['remaining_stores']=sum(s['status']!='observed_partial' for s in run['states'])
        atomic_json(run_path,run)
        errors=coverage_checkpoints(directory,run)
        if run.get('checkpoint_export_errors')!=errors:
            run['checkpoint_export_errors']=errors;atomic_json(run_path,run)
        atomic_json(ROOT/'data/current_full_collection.json',dict(directory=str(directory),manifest=str(run_path),
            status=run['status'],worker_pid=os.getpid(),schema_version=4,
            scheduled_stores=len(targets),phase=run['phase'],checkpoint_at=run['checkpoint_at']))

    def snapshot():
        run['discovery_summary']=checkpoint(directory,workbook)
        save()

    save()
    try:
        assert_device_allowed(device)
        if run['phase']=='county_discovery':
            for task in run['county_tasks']:
                if task['status'] in {'blocked','needs_review'}:
                    task['status']='retry_pending'
            while True:
                queue=[t for t in run['county_tasks'] if t['status'] in {'pending','retry_pending','running'}
                       and t['attempts'] < run['config']['retry_rounds']]
                queue.sort(key=lambda task:task['attempts'])
                if not queue:break
                if any(t['attempts'] for t in queue):
                    time.sleep(min(60,run['config']['retry_delay']))
                for task in queue:
                    assert_device_allowed(device)
                    task.update(status='running',attempts=task['attempts']+1)
                    step=dict(city_code=task['city_code'],district_code=task['district_code'],
                              attempt=task['attempts'],started_at=now(),status='running')
                    run['county_attempts'].append(step);save()
                    result=collect_city(task['city_code'],limit=20,
                        page_limit=run['config']['page_limit'],include_covered=True,execute=True,
                        output=directory/f'county-{task["district_code"]}-{task["attempts"]}.json',
                        product_scope='all',menu_shop_limit=3,menu_page_limit=run['config']['menu_page_limit'],
                        native_service_chain=True,merchant_scope='beer_all_merchants',shop_query='啤酒',
                        only_district_codes=[task['district_code']])
                    kind=failure_kind(result)
                    has_search=any(s.get('shop_search',{}).get('evidence_ids') for s in result.get('steps',[]))
                    task.update(status=kind or ('visited_partial' if has_search else 'retry_pending'),
                                reason=result.get('reason',''))
                    step.update(status=task['status'],finished_at=now(),result=result);save()
                    snapshot()
                    if kind in {'blocked','needs_review'}:
                        run.update(status=kind,reason=result.get('reason',kind));return run
            for task in run['county_tasks']:
                if task['status'] in {'retry_pending','running'}:task['status']='retry_exhausted'
            run['phase']='registry_targets';save()
        # The shared discovery sweep never substitutes for the entire source list.
        for index,target in enumerate(targets):
            key=target['target_id']
            previous=run['registry_child_runs'].get(key)
            if previous and previous.get('status') not in {'blocked','needs_review','running'}:
                continue
            assert_device_allowed(device)
            child=directory/'registry'/f'{index:05d}'
            base_attempts=previous.get('base_attempts',0) if previous else run['states'][index].get('attempts',0)
            remaining=run['config']['retry_rounds']-base_attempts
            if remaining <= 0:
                run['states'][index]['status']='retry_exhausted'
                run['registry_child_runs'][key]=dict(status='retry_exhausted',base_attempts=base_attempts)
                save();continue
            run['registry_child_runs'][key]=dict(status='running',directory=str(child),base_attempts=base_attempts);save()
            result=collect_region(workbook,child,all_regions=True,store_limit=1,store_offset=index,
                district_limit=run['config']['district_limit'],page_limit=run['config']['page_limit'],
                menu_page_limit=run['config']['menu_page_limit'],retry_rounds=remaining,
                retry_delay=run['config']['retry_delay'],execute=True,resume=(child/'run.json').exists())
            run['registry_child_runs'][key]=dict(status=result['status'],directory=str(child),base_attempts=base_attempts,
                product_rows=result.get('product_rows',0),accepted_price_rows=result.get('accepted_price_rows',0))
            run['states'][index]=result['states'][0]
            run['states'][index]['attempts']=base_attempts+result['states'][0].get('attempts',0)
            save();snapshot()
            if result['status'] in {'blocked','needs_review'}:
                run.update(status=result['status'],reason=result.get('reason','registry_child_requires_review'));return run
        run.update(status='partial',phase='coverage_review',reason='menus_variants_and_unresolved_targets_require_coverage_review')
    except Exception as error:
        try:assert_device_allowed(device);kind='needs_review'
        except RuntimeError:kind='blocked'
        run.update(status=kind,reason=f'{type(error).__name__}: {error}')
    finally:
        run.update(auto_running=False,finished_at=now());save()
    return run


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--directory',required=True)
    parser.add_argument('--workbook',required=True)
    parser.add_argument('--adopt-v3',action='store_true')
    parser.add_argument('--new-run',action='store_true',help='Create a new full workbook run before executing real UI')
    args=parser.parse_args()
    if args.new_run and args.adopt_v3:parser.error('--new-run and --adopt-v3 cannot be combined')
    if args.new_run:create_full_run(args.directory,args.workbook)
    report=execute(args.directory,args.workbook,adopt_v3=args.adopt_v3)
    print(json.dumps({k:report.get(k) for k in ['status','reason','phase','discovery_summary']},ensure_ascii=False,indent=2))
