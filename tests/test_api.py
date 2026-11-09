import json
from fastapi.testclient import TestClient
from beer_system.app import app
from beer_system.store import seed_demo

client=TestClient(app)

def test_health():
 r=client.get('/api/v1/health');assert r.status_code==200 and r.json()['ok']

def test_home():assert client.get('/').status_code==200

def test_dashboard_excludes_demo_when_requested():
 seed_demo()
 d=client.get('/api/v1/dashboard?include_demo=false').json()['data'];assert d['beer_skus']==0
 d=client.get('/api/v1/dashboard?include_demo=true').json()['data'];assert d['beer_skus']==5

def test_products_filter_by_channel():
 seed_demo()
 d=client.get('/api/v1/products?channel=flash').json();assert d['meta']['total']==5
 assert client.get('/api/v1/products?channel=food').json()['meta']['total']==0

def test_export_includes_origin_and_bom():
 seed_demo();r=client.get('/api/v1/exports/prices.csv?include_demo=true');assert r.status_code==200
 assert r.content.startswith('\ufeff'.encode('utf-8'))
 assert b'synthetic' in r.content

def test_export_production_is_empty():
 seed_demo();r=client.get('/api/v1/exports/prices.csv?include_demo=false');assert b'synthetic' not in r.content

def test_coverage_21():assert len(client.get('/api/v1/coverage').json()['data'])==21

def test_location_validation():
 r=client.post('/api/v1/locations',json={'label':'测试点','city_code':'999999'});assert r.status_code==422

def test_job_blocked_if_unvalidated():
 r=client.post('/api/v1/jobs',json={'job_type':'SHOP_DISCOVERY','channel':'flash'});assert r.status_code==201
 assert r.json()['status']=='blocked'

def test_job_queue_cancel():
 r=client.post('/api/v1/jobs',json={'job_type':'UI_PROBE','channel':'flash'});id_=r.json()['id']
 assert r.json()['status']=='queued'
 assert client.post('/api/v1/jobs/'+id_+'/cancel').json()['status']=='cancelled'

def test_json_import_rejects_many():
 r=client.post('/api/v1/imports/json',json={'payload':{'products':[{}]*5001}});assert r.status_code==422

def test_price_history_endpoint():
 seed_demo();sku=client.get('/api/v1/products').json()['data'][0]['id']
 assert client.get(f'/api/v1/products/{sku}/prices').status_code==200
 assert client.get('/api/v1/products/bad-id/prices').status_code==404

def test_ui_probe_job_missing_package_blocks():
 r=client.post('/api/v1/jobs',json={'job_type':'UI_PROBE','channel':'flash'}); assert r.json()['status']=='queued'
 w=client.post('/api/v1/jobs/run-one').json()['data'];assert w['status']=='blocked'
 assert '包名' in w['error']
