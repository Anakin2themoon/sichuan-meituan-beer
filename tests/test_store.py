import json
from beer_system.settings import ROOT
from beer_system.store import add_location,connect,ingest_products,seed_demo,rows

def test_source_baijiu_excluded():
 data=json.loads((ROOT/'fixtures/source_baijiu_chengdu.json').read_text(encoding='utf-8'))
 c=ingest_products(data,'fixture');assert c['received']==9 and c['beers']==0 and c['excluded']==9
 assert rows('SELECT COUNT(*) n FROM products')[0]['n']==0

def test_demo_beer_and_nonbeer():
 r=seed_demo(); assert r['received']==8 and r['beers']==5 and r['excluded']==3
 assert rows("SELECT COUNT(*) n FROM products WHERE category='beer'")[0]['n']==5

def test_idempotent_import():
 seed_demo();seed_demo();assert rows('SELECT COUNT(*) n FROM prices')[0]['n']==5

def test_two_locations_distinct_price_snapshots():
 payload={'city':'成都市','location_label':'成都测试地址一','fetched_at':'2026-11-01T12:00:00+08:00',
   'products':[{'name':'雪花啤酒 500ml','store':'测试店','shop_id':'ID1','sku_id':'ID2','price':'9.00'}]}
 ingest_products(payload,'user_import')
 payload['location_label']='成都测试地址二';payload['products'][0]['price']='10.00'
 ingest_products(payload,'user_import')
 assert rows('SELECT COUNT(*) n FROM shops')[0]['n']==1
 assert rows('SELECT COUNT(*) n FROM prices')[0]['n']==2

def test_shop_without_id_not_cross_merged():
 d={'city':'成都市','location_label':'位置1','products':[{'name':'啤酒 500ml','store':'同名店','price':'2.00'}]}
 ingest_products(d,'user_import');d['location_label']='位置2';ingest_products(d,'user_import')
 assert rows('SELECT COUNT(*) n FROM shops')[0]['n']==2

def test_spu_different_sku():
 d={'city':'成都市','products':[
 {'name':'雪花啤酒 330ml','store':'商家甲','shop_id':'s1','spu_id':'spu1','sku_id':'sku1','price':'3.00'},
 {'name':'雪花啤酒 500ml','store':'商家甲','shop_id':'s1','spu_id':'spu1','sku_id':'sku2','price':'4.00'}]}
 ingest_products(d,'user_import');assert rows('SELECT COUNT(*) n FROM products')[0]['n']==2

def test_price_is_current_not_original():
 ingest_products({'products':[{'name':'雪花啤酒500ml','store':'示例','price':'39.90','original_price':'66.00'}]},'user_import')
 p=rows('SELECT * FROM prices')[0]; assert p['current_price']=='39.90' and p['strikethrough_price']=='66.00' and p['list_price'] is None

def test_sales_no_scope_assumption():
 ingest_products({'products':[{'name':'雪花啤酒 500ml','store':'示例','price':'9','sales':'月售100+'}]},'user_import')
 s=rows('SELECT * FROM sales')[0];assert s['scope']=='unknown' and s['exact_value'] is None and s['lower_bound']==100

def test_city_seed_count():
 assert rows("SELECT COUNT(*) n FROM areas WHERE level='city'")[0]['n']==21
 assert rows("SELECT COUNT(*) n FROM areas WHERE level='district'")[0]['n']==183

def test_area_location_insert_idempotency():
 x=add_location('成都示例',city_code='510100');y=add_location('成都示例',city_code='510100');assert x==y

def test_ambiguous_brand_goes_review():
 ingest_products({'products':[{'name':'青岛 500ml','store':'测试店','price':'4.00'}]},'user_import')
 assert rows('SELECT category FROM products')[0]['category']=='review'
 assert rows('SELECT COUNT(*) n FROM reviews')[0]['n']==1
