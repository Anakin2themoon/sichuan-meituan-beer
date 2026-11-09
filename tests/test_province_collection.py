import pytest
from beer_system.province_collection import plan_targets,collect_province,sync_menu_backlog
from beer_system.store import rows


def test_dry_plan_is_scoped_and_does_not_touch_app_or_create_locations():
    result=collect_province('510300','food',5)
    assert all(t['city_code']=='510300' for t in result['targets'])
    assert result['execute'] is False and not result['auto_running']
    assert rows('SELECT count(*) n FROM locations')[0]['n']==0
    assert rows('SELECT count(*) n FROM province_collection_batches')[0]['n']==0


@pytest.mark.parametrize('city,limit',[('110100',1),('510100',0),('510100',6)])
def test_unknown_city_or_unbounded_batch_rejected(city,limit):
    with pytest.raises(ValueError):plan_targets(city,'food',limit)


def test_flash_never_reuses_food_adapter(monkeypatch):
    import beer_system.live_address as live
    import beer_system.province_collection as module
    monkeypatch.setattr(module,'assert_collection_enabled',lambda: None)
    monkeypatch.setattr(live,'run_food_address',lambda target:pytest.fail('wrong channel must not touch device'))
    assert collect_province('510100','flash',execute=True)['actions']==0


def test_address_failure_is_saved_and_stops_before_other_targets(monkeypatch,tmp_path):
    import beer_system.live_address as live
    import beer_system.live_food_discovery as discovery
    import beer_system.device_gate as gate
    import beer_system.province_collection as module
    monkeypatch.setattr(module,'assert_collection_enabled',lambda: None)
    monkeypatch.setattr(gate,'ROOT',tmp_path);monkeypatch.setenv('ANDROID_UDID','synthetic-batch-device')
    calls=[]
    def address(target):
        calls.append(target)
        return {'status':'needs_review','reason':'city_not_confirmed'}
    monkeypatch.setattr(live,'run_food_address',address)
    monkeypatch.setattr(discovery,'run_food_discovery',lambda *a,**k:pytest.fail('must not discover'))
    result=collect_province('510100','food',5,execute=True)
    assert len(calls)==1 and result['status']=='needs_review' and len(result['steps'])==1
    assert rows('SELECT count(*) n FROM locations')[0]['n']==0
    assert result['menus_completed']==0


def test_challenge_stops_batch_and_persists_gate(monkeypatch,tmp_path):
    import beer_system.live_address as live
    import beer_system.device_gate as gate
    import beer_system.province_collection as module
    monkeypatch.setattr(module,'assert_collection_enabled',lambda: None)
    monkeypatch.setattr(gate,'ROOT',tmp_path);monkeypatch.setenv('ANDROID_UDID','synthetic-batch-device')
    def address(target):
        gate.mark_blocked('synthetic-batch-device','身份核实','synthetic-evidence')
        return {'status':'blocked','reason':'身份核实'}
    monkeypatch.setattr(live,'run_food_address',address)
    result=collect_province('510100','food',5,execute=True)
    assert result['status']=='blocked' and len(result['steps'])==1
    with pytest.raises(RuntimeError,match='device_blocked'):collect_province('510100','food',5,execute=True)


def test_unbound_or_demo_shops_do_not_enter_menu_backlog():
    from beer_system.store import seed_demo
    seed_demo()
    assert sync_menu_backlog()['states']==[]
