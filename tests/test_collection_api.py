from fastapi.testclient import TestClient
from beer_system.app import app
from beer_system.store import rows

client=TestClient(app)


def test_collection_reads_and_missing_device_is_explicit():
    for path in ('tasks','menu-sessions','qualified-prices','menu-backlog','variant-inspections','beer-observations'):
        response=client.get('/api/v1/collection/'+path)
        assert response.status_code==200 and response.json()['data']==[]
    assert client.post('/api/v1/collection/run-one').status_code==409


def test_raw_beer_export_keeps_semantics_separate():
    response=client.get('/api/v1/exports/beer-observations.csv')
    assert response.status_code==200 and response.content.startswith(b'\xef\xbb\xbf')
    assert 'price_semantics' in response.text and len(response.text.splitlines())==1


def test_queue_create_cancel_and_no_auto_execution(monkeypatch):
    monkeypatch.setenv('ANDROID_UDID','synthetic-device')
    request={'kind':'food_menu','scope_key':'one','payload':{'shop_id':'s','confirmation_id':'c'}}
    response=client.post('/api/v1/collection/tasks',json=request)
    assert response.status_code==200 and not response.json()['auto_running']
    key=response.json()['task_id']
    assert rows('SELECT attempt_count FROM collection_tasks')[0]['attempt_count']==0
    assert client.post('/api/v1/collection/tasks/'+key+'/cancel').status_code==200
    assert client.post('/api/v1/collection/tasks/'+key+'/cancel').status_code==409


def test_worker_records_partial_result_without_retry(monkeypatch):
    monkeypatch.setenv('ANDROID_UDID','synthetic-device')
    import beer_system.collection_worker as worker
    # This test exercises the worker state machine with a synthetic device;
    # the real collection pause file must remain authoritative in production.
    monkeypatch.setattr(worker, 'assert_collection_enabled', lambda: None)
    monkeypatch.setattr(worker,'dispatch',lambda _: {'status':'partial_unverified_end','reason':'step_limit'})
    client.post('/api/v1/collection/tasks',json={'kind':'food_menu','scope_key':'one','payload':{'shop_id':'s','confirmation_id':'c'}})
    response=client.post('/api/v1/collection/run-one')
    assert response.json()['status']=='partial'
    assert client.post('/api/v1/collection/run-one').json()['status']=='idle'
    assert rows('SELECT attempt_count FROM collection_tasks')[0]['attempt_count']==1
