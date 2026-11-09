import json
import pytest
import beer_system.chengdu_collection as module


def setup(monkeypatch):
    monkeypatch.setenv('ANDROID_UDID','test-device')
    monkeypatch.setattr(module,'rows',lambda *a:[{'id':'point','label':'公共点','district_code':'510104','district_name':'锦江区'}])
    monkeypatch.setattr(module,'route_to_food',lambda:None)


def test_address_review_stops_without_visiting_next_point(tmp_path,monkeypatch):
    setup(monkeypatch);calls=[]
    monkeypatch.setattr(module,'run_food_address',lambda target:calls.append(target) or {'status':'needs_review','reason':'label_mismatch'})
    monkeypatch.setattr(module,'navigate',lambda _:pytest.fail('No flash navigation after failed address'))
    path=tmp_path/'progress.json';result=module.collect_known_chengdu_points(['a','b'],path)
    assert len(calls)==1 and result['status']=='needs_review' and not result['auto_running']
    assert json.loads(path.read_text(encoding='utf-8'))==result
    assert not path.with_suffix('.json.tmp').exists()


def test_bound_job_never_claims_complete_city(tmp_path,monkeypatch):
    setup(monkeypatch)
    monkeypatch.setattr(module,'run_food_address',lambda _: {'status':'address_confirmed'})
    monkeypatch.setattr(module,'navigate',lambda _: {'city_context_id':'context'})
    monkeypatch.setattr(module,'collect_visible_flash',lambda *a:{'status':'partial','pages':3})
    result=module.collect_known_chengdu_points(['a'],tmp_path/'progress.json',3)
    assert result['status']=='partial' and not result['full_chengdu_coverage'] and not result['auto_running']


def test_blocked_device_does_not_route_or_retry(tmp_path,monkeypatch):
    setup(monkeypatch)
    def blocked(_):raise RuntimeError('blocked')
    monkeypatch.setattr(module,'assert_device_allowed',blocked)
    monkeypatch.setattr(module,'route_to_food',lambda:pytest.fail('No action on stopped device'))
    result=module.collect_known_chengdu_points(['a','b'],tmp_path/'progress.json')
    assert result['status']=='blocked' and len(result['points'])==1 and not result['auto_retry']
