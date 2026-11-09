import csv
import json
import pytest
from beer_system.search_snapshot import import_snapshot
from beer_system.liquor_catalogue import build_liquor_catalogue,export_liquor_catalogue


def snapshot(city='自贡市'):
    return {'appid':'unit-test-source','api':'/unit-test','keyword':'酒','province':'四川省','city':city,
        'latitude':30.0,'longitude':104.0,'fetched_at':'2026-11-06T04:00:00+00:00','module_count':1,
        'product_count':3,'products':[
            {'name':'白酒500ml','store':'1919酒类直供（测试店）','price':'100','original_price':'120',
             'sales':None,'delivery':None,'spu_id':'123','sku_id':'456','image':None},
            {'name':'首瓶青岛啤酒500ml','store':'1919酒类直供（测试店）','price':'0.1','original_price':'8',
             'sales':None,'delivery':None,'spu_id':None,'sku_id':None,'image':None},
            {'name':'青岛啤酒500ml','store':'测试餐厅','price':'8','original_price':'8',
             'sales':None,'delivery':None,'spu_id':None,'sku_id':None,'image':None}]}


def test_all_goods_in_liquor_shops_are_exported_across_cities_without_claiming_census(tmp_path):
    import_snapshot(snapshot());import_snapshot(snapshot('绵阳市'))
    report=build_liquor_catalogue()
    assert len(report['products'])==2 and len(report['rejected_prices'])==2
    assert len(report['merchant_review'])==2 and all(p['store']=='测试餐厅' for p in report['merchant_review'])
    assert {p['city_code'] for p in report['products']}=={'510300','510700'}
    assert all(p['name']=='白酒500ml' for p in report['products'])
    assert not report['manifest']['coverage_complete']
    assert len(report['manifest']['cities'])==21
    export_liquor_catalogue(tmp_path/'export')
    with (tmp_path/'export/sichuan_liquor_products.csv').open(encoding='utf-8-sig',newline='') as f:
        data=list(csv.DictReader(f))
    assert len(data)==2 and data[0]['sku_id']=='456'
    assert (tmp_path/'export/merchant_review.csv').is_file()
    with (tmp_path/'export/all_observed_liquor_products.csv').open(encoding='utf-8-sig',newline='') as f:
        all_goods=list(csv.DictReader(f))
    assert len(all_goods)==4
    rejected=[p for p in all_goods if p['price_status']=='excluded_see_price_audit']
    assert len(rejected)==2 and all(p['price']==p['price_raw']=='' for p in rejected)
    assert all(p['original_price']=='8' for p in rejected)
    assert json.loads((tmp_path/'export/coverage_manifest.json').read_text(encoding='utf-8'))['accepted_observations']==2
    with pytest.raises(ValueError,match='must_be_empty'):export_liquor_catalogue(tmp_path/'export')


def test_fixture_goods_and_outside_sichuan_do_not_enter_export():
    import_snapshot(snapshot(),origin='fixture')
    p=snapshot();p['province']='广东省';p['city']='广州市';import_snapshot(p)
    assert build_liquor_catalogue()['products']==[]
