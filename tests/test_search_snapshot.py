import copy
import json
from pathlib import Path
import pytest
from pydantic import ValidationError
from fastapi.testclient import TestClient
from beer_system.app import app
from beer_system.settings import ROOT
from beer_system.search_snapshot import import_snapshot,SearchSnapshot
from beer_system.chengdu_report import build_chengdu_report,export_chengdu_report
from beer_system.merchant_focus import classify_merchant
from beer_system.store import rows


def payload():
    return {'appid':'wxc341b03f979e49ad','api':'/wxsg/v2/search/globalpage','keyword':'啤酒',
      'province':'四川省','city':'成都市','latitude':30.657212,'longitude':104.066541,
      'fetched_at':'2026-09-11T03:15:32.602Z','module_count':10,'product_count':1,
      'products':[{'name':'青岛全麦白啤500ml*4','store':'1919酒类直供（成华天祥街店）','price':'25.9',
        'original_price':'33','sales':'月售100+','delivery':'37分钟','spu_id':'90071992547409931111',
        'sku_id':'00090071992547409937777','image':'https://img.meituan.net/public/example.png'}]}


def test_contract_preserves_large_string_ids_and_source_fields():
    data=payload();first=import_snapshot(data);second=import_snapshot(data)
    assert first['created'] and not second['created']
    product=rows('SELECT * FROM search_snapshot_products')[0]
    assert product['source_sku_id']==data['products'][0]['sku_id']
    assert product['sales_raw']=='月售100+' and product['delivery_raw']=='37分钟'
    assert product['image_url']==data['products'][0]['image']
    assert not rows('SELECT * FROM products') and not rows('SELECT * FROM prices')
    result=build_chengdu_report()
    assert result['snapshot']==data
    assert result['manifest']['coverage_complete'] is False
    assert result['observations'][0]['price_semantics']=='source_unspecified'


def test_user_white_spirit_example_is_fixture_and_zero_beer():
    data=json.loads((ROOT/'fixtures/source_baijiu_chengdu.json').read_text(encoding='utf-8'))
    result=import_snapshot(data)
    assert result['origin']=='fixture' and result['received']==9 and result['beer_rows']==0
    stored=rows('SELECT * FROM search_snapshot_products ORDER BY row_number')
    assert len(stored)==9
    assert stored[0]['source_spu_id']=='19241521389'
    assert stored[0]['source_sku_id']=='32318202075'
    assert stored[0]['sales_raw']=='月售93' and stored[0]['delivery_raw']=='68分钟'
    assert all(item['beer_classification']=='non_beer' for item in stored)
    assert build_chengdu_report()['snapshot']['products']==[]
    assert not rows('SELECT * FROM products')
    assert not rows('SELECT * FROM prices')


@pytest.mark.parametrize('mutation',[
    lambda p:p.update(product_count=2),
    lambda p:p.update(module_count=True),
    lambda p:p.update(latitude=91),
    lambda p:p.update(fetched_at='2026-09-11T03:15:32'),
    lambda p:p.update(api='https://example.org/private'),
    lambda p:p['products'][0].update(sku_id=123456),
    lambda p:p['products'][0].update(price=25.9),
    lambda p:p['products'][0].update(price='NaN'),
    lambda p:p['products'][0].update(image='file:///local'),
    lambda p:p.update(cookie='not_allowed'),
])
def test_bad_contract_rejected_atomically(mutation):
    data=payload();mutation(data)
    with pytest.raises(ValidationError):import_snapshot(data)
    assert not rows('SELECT * FROM search_snapshots')


@pytest.mark.parametrize('name,expected,included',[
    ('京东酒世界（春熙路店）','alcohol_retail_name_candidate',True),
    ('1919酒类直供（成华天祥街店）','alcohol_retail_name_candidate',True),
    ('酒小二（成都店）','alcohol_retail_name_candidate',True),
    ('松鼠便利(红星路)','mixed_retail_excluded',False),
    ('某某精酿烧烤餐厅','restaurant_excluded',False),
    ('1919酒馆','restaurant_excluded',False),
    ('精酿啤酒屋','needs_review',False),
])
def test_specialist_names_do_not_prove_exclusivity(name,expected,included):
    result=classify_merchant(name)
    assert result['classification']==expected and result['include_candidate']==included
    assert not result['only_alcohol_verified']


def test_filter_excludes_restaurants_grocery_nonbeer_and_other_city():
    data=payload()
    data['products']+=[{**data['products'][0],'store':'啤酒烧烤餐厅'},
                       {**data['products'][0],'store':'便利超市'},
                       {**data['products'][0],'name':'五粮液白酒500ml'}]
    data['product_count']=4;import_snapshot(data)
    other=payload();other['city']='自贡市';import_snapshot(other)
    result=build_chengdu_report()
    assert result['snapshot']['product_count']==1
    assert len(result['filter_audit'])==4


def test_multiple_points_do_not_fabricate_single_coordinate_or_timestamp():
    import_snapshot(payload());second=payload();second['latitude']=30.7;second['fetched_at']='2026-09-12T03:15:32+00:00';import_snapshot(second)
    result=build_chengdu_report()
    assert result['snapshot']['latitude'] is None and result['snapshot']['fetched_at'] is None
    assert len(result['observations'])==2


def test_local_report_writes_schema_and_manifest_without_overwriting(tmp_path):
    import_snapshot(payload());target=tmp_path/'report'
    result=export_chengdu_report(target)
    assert Path(result['archive']).is_file()
    assert json.loads((target/'chengdu_beer_snapshot.json').read_text(encoding='utf-8'))==payload()
    assert (target/'chengdu_beer_observations.csv').read_bytes().startswith(b'\xef\xbb\xbf')
    with pytest.raises(ValueError,match='must_be_empty'):export_chengdu_report(target)


def test_existing_import_endpoint_routes_dictionary_to_staging():
    client=TestClient(app)
    response=client.post('/api/v1/imports/json',json={'payload':payload()})
    assert response.status_code==200 and response.json()['meta']['staging_only']
    assert client.get('/api/v1/exports/chengdu-alcohol.json').json()==payload()
    assert client.get('/api/v1/schema/search-snapshot').status_code==200
    assert not rows('SELECT * FROM prices')


@pytest.mark.parametrize('price,original,label',[
    ('0.1','8','首瓶青岛啤酒500ml'),
    ('8','12','新客青岛啤酒500ml'),
    ('8','12','领券青岛啤酒500ml'),
    ('0.01','8','青岛啤酒500ml'),
    ('2','100','青岛啤酒500ml'),
])
def test_report_rejects_promotional_prices_without_replacing_with_original(tmp_path,price,original,label):
    data=payload();data['products'][0].update(price=price,original_price=original,name=label)
    import_snapshot(data)
    result=build_chengdu_report()
    assert result['snapshot']['product_count']==0
    assert result['observations']==[]
    assert result['price_rejected'][0]['price']==price
    assert result['price_rejected'][0]['original_price']==original
    export_chengdu_report(tmp_path/'strict')
    assert label in (tmp_path/'strict/rejected_prices.csv').read_text(encoding='utf-8-sig')
    assert label not in (tmp_path/'strict/chengdu_beer_snapshot.json').read_text(encoding='utf-8')
