import json
from pathlib import Path
import pytest


def setup_batch(tmp_path,monkeypatch):
    import beer_system.full_workbook_run as module
    (tmp_path/'config').mkdir()
    (tmp_path/'config/sichuan_183_counties_2025.csv').write_text(
        'code,city_code,name\n510104,510100,锦江区\n510105,510100,青羊区\n510302,510300,自流井区\n',encoding='utf-8')
    targets=[dict(target_id=str(i),city_code=city,store=name,source_sha256='sha',status='pending')
             for i,city,name in [(0,'510100','东店'),(1,'510300','西店')]]
    monkeypatch.setattr(module,'ROOT',tmp_path)
    monkeypatch.setattr(module,'load_targets',lambda path:targets)
    monkeypatch.setattr(module,'assert_device_allowed',lambda device:None)
    # Synthetic execution is explicitly enabled per test; production still
    # reads data/collection_pause.json and refuses while paused.
    monkeypatch.setattr(module,'assert_collection_enabled',lambda: None)
    monkeypatch.setattr(module,'checkpoint',lambda *a:dict(fresh_observations=0))
    monkeypatch.setenv('ANDROID_UDID','synthetic-test-device')
    (tmp_path/'data').mkdir()
    directory=tmp_path/'result/run';directory.mkdir(parents=True)
    run=dict(schema_version=3,status='interrupted_for_shared_county_scheduler',started_at='2026-11-08T04:32:00+08:00',
        config=dict(source_sha256='sha',all_regions=True,retry_rounds=2,retry_delay=0,page_limit=10,
                    menu_page_limit=60,district_limit=20),scheduled_stores=2,
        states=[dict(target=t,status='pending',attempts=0) for t in targets])
    (directory/'run.json').write_text(json.dumps(run),encoding='utf-8')
    return module,directory,targets


def test_shared_counties_interleave_cities_and_all_source_targets_still_run(tmp_path,monkeypatch):
    module,directory,targets=setup_batch(tmp_path,monkeypatch)
    calls=[]
    def city(code,**kwargs):
        calls.append(('county',code,kwargs['only_district_codes'][0]))
        assert kwargs['shop_query']=='啤酒' and kwargs['menu_shop_limit']==3
        assert 'target_store_name' not in kwargs
        return dict(status='partial',steps=[dict(status='partial',shop_search=dict(evidence_ids=['e']))])
    def registry(path,child,**kwargs):
        calls.append(('registry',kwargs['store_offset']))
        assert kwargs['all_regions'] and kwargs['store_limit']==1
        return dict(status='partial',states=[dict(target=targets[kwargs['store_offset']],status='retry_exhausted')])
    monkeypatch.setattr(module,'collect_city',city);monkeypatch.setattr(module,'collect_region',registry)
    report=module.execute(directory,'source',adopt_v3=True)
    assert calls==[('county','510100','510104'),('county','510300','510302'),('county','510100','510105'),
                   ('registry',0),('registry',1)]
    assert report['status']=='partial' and report['counties_visited']==3 and report['remaining_stores']==2
    assert (directory/'before-shared-county-scheduler.json').is_file()
    assert not report.get('coverage_complete',False)


def test_blocked_county_stops_all_phases_without_registry_calls(tmp_path,monkeypatch):
    module,directory,targets=setup_batch(tmp_path,monkeypatch)
    calls=[]
    def city(*args,**kwargs):
        calls.append('county');return dict(status='blocked',reason='captcha')
    monkeypatch.setattr(module,'collect_city',city)
    monkeypatch.setattr(module,'collect_region',lambda *a,**kw:pytest.fail('registry ran after captcha'))
    result=module.execute(directory,'source',adopt_v3=True)
    assert calls==['county'] and result['status']=='blocked'
    assert not result['auto_running'] and result['county_tasks'][0]['status']=='blocked'


def test_live_old_worker_is_not_silently_adopted(tmp_path,monkeypatch):
    module,directory,targets=setup_batch(tmp_path,monkeypatch)
    path=directory/'run.json';run=json.loads(path.read_text());run['status']='running'
    path.write_text(json.dumps(run),encoding='utf-8')
    with pytest.raises(ValueError,match='stop_and_record'):
        module.execute(directory,'source',adopt_v3=True)


def test_new_run_plans_every_target_once_and_refuses_overwrite(tmp_path,monkeypatch):
    module,directory,targets=setup_batch(tmp_path,monkeypatch)
    new=tmp_path/'result/new-run'
    result=module.create_full_run(new,'source')
    assert result['scheduled_stores']==2 and len(result['county_tasks'])==3
    assert result['schema_version']==4 and result['data_schema_version']==3
    assert result['coverage_complete'] is False
    with pytest.raises(FileExistsError):module.create_full_run(new,'source')


def test_live_full_worker_prevents_duplicate_execution(tmp_path,monkeypatch):
    module,directory,targets=setup_batch(tmp_path,monkeypatch)
    new=tmp_path/'result/new-run';r=module.create_full_run(new,'source')
    r.update(status='running',worker_pid=123456)
    (new/'run.json').write_text(json.dumps(r),encoding='utf-8')
    monkeypatch.setattr(module,'process_is_live',lambda pid:True)
    with pytest.raises(ValueError,match='still_running'):
        module.execute(new,'source')


def test_resume_visits_unattempted_counties_before_retries(tmp_path,monkeypatch):
    module,directory,targets=setup_batch(tmp_path,monkeypatch)
    new=tmp_path/'result/new-run';r=module.create_full_run(new,'source')
    r['county_tasks'][0].update(status='retry_pending',attempts=1)
    r['county_tasks'][1].update(status='needs_review',attempts=1)
    (new/'run.json').write_text(json.dumps(r),encoding='utf-8')
    calls=[]
    def city(*args,**kwargs):
        calls.append(kwargs['only_district_codes'][0]);return dict(status='blocked',reason='captcha')
    monkeypatch.setattr(module,'collect_city',city)
    monkeypatch.setattr(module,'collect_region',lambda *a,**kw:pytest.fail('registry started after blocked'))
    report=module.execute(new,'source')
    assert calls==['510105'] and report['status']=='blocked'


def test_coverage_csv_removes_stale_running_and_keeps_partial_store_pending(tmp_path,monkeypatch):
    import csv
    module,directory,targets=setup_batch(tmp_path,monkeypatch)
    run=json.loads((directory/'run.json').read_text(encoding='utf-8'))
    run.update(status='blocked',reason='platform_access_error_H403',county_tasks=module.county_tasks(targets),county_attempts=[])
    run['states'][1]['status']='observed_partial'
    (directory/'before-shared-county-scheduler.json').write_text('{}',encoding='utf-8')
    (directory/'store-00000-1.json').write_text(json.dumps(dict(city_code='510100',steps=[dict(
        district_code='510104',address=dict(status='address_confirmed'),
        shop_search=dict(query='东店',evidence_ids=['legacy-evidence']))])),encoding='utf-8')
    (directory/'待补采门店.csv').write_text('status\nrunning\n',encoding='utf-8-sig')
    assert module.coverage_checkpoints(directory,run)==[]
    with (directory/'待补采门店.csv').open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
    assert len(rows)==2 and {r['status'] for r in rows}=={'pending','observed_partial'}
    assert all(r['batch_status']=='blocked' and r['global_block_reason']=='platform_access_error_H403' for r in rows)
    with (directory/'区县覆盖进度.csv').open(encoding='utf-8-sig',newline='') as f:counties=list(csv.DictReader(f))
    assert len(counties)==3 and counties[0]['status']=='pending'
    assert counties[0]['address_confirmation_observed']=='True' and counties[0]['shop_search_observed']=='True'
    assert counties[0]['shared_beer_search_observed']=='False' and counties[0]['full_county_coverage_verified']=='False'


def test_locked_derived_csv_is_reported_without_throwing_away_progress(tmp_path,monkeypatch):
    module,directory,targets=setup_batch(tmp_path,monkeypatch)
    run=json.loads((directory/'run.json').read_text(encoding='utf-8'))
    def locked(*a):raise PermissionError('file open in another application')
    monkeypatch.setattr(module,'write_csv',locked)
    errors=module.coverage_checkpoints(directory,run)
    assert len(errors)==3 and all(e['error_type']=='PermissionError' for e in errors)
    assert (directory/'run.json').is_file()
