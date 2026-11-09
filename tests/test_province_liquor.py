import json
import pytest
import beer_system.province_liquor as module


def test_preview_has_all_21_cities_and_no_execution(tmp_path,monkeypatch):
    monkeypatch.setattr(module,'collect_city',lambda *a,**kw:pytest.fail('preview must not execute'))
    path=tmp_path/'preview';r=module.collect_liquor_province(path)
    assert len(r['cities'])==21 and r['product_scope']=='all'
    assert not r['coverage_complete'] and not path.exists()


def test_global_verification_stop_saves_existing_csv_without_running_next_city(tmp_path,monkeypatch):
    calls=[]
    def city(code,**kw):
        calls.append((code,kw));return {'run_id':'unit-test-run','status':'blocked'}
    monkeypatch.setattr(module,'collect_city',city)
    r=module.collect_liquor_province(tmp_path/'run',execute=True)
    assert r['status']=='blocked' and not r['auto_running']
    assert len(calls)==1 and calls[0][1]['product_scope']=='all'
    assert (tmp_path/'run/csv-final/sichuan_liquor_products.csv').is_file()
    assert json.loads((tmp_path/'run/progress.json').read_text(encoding='utf-8'))==r
    assert not r['coverage_complete']


def test_distinct_city_failures_stop_after_three_and_preserve_progress(tmp_path,monkeypatch):
    monkeypatch.setattr(module,'collect_city',lambda *a,**kw:{'run_id':'unit-test-run','status':'needs_review'})
    r=module.collect_liquor_province(tmp_path/'run',execute=True)
    assert r['status']=='needs_review' and len(r['steps'])==3
    assert not r['auto_running']


def test_unknown_city_is_rejected_before_any_execution(tmp_path):
    with pytest.raises(ValueError):module.collect_liquor_province(tmp_path/'run',execute=True,city_codes=['110100'])
    assert not (tmp_path/'run').exists()


def test_device_context_failure_stops_province_after_one_city(tmp_path,monkeypatch):
    monkeypatch.setattr(module,'collect_city',lambda *a,**kw:{'run_id':'unit-test-run','status':'needs_review','reason':'device_context_requires_review'})
    r=module.collect_liquor_province(tmp_path/'run',execute=True)
    assert r['reason']=='device_context_requires_review' and len(r['steps'])==1
