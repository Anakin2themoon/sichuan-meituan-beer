import csv
import pytest
from beer_system.campfire_bridge import HEADERS,import_product_csv
from beer_system.store import rows


def export(tmp_path,shop='示例门店（演示）',name='示例啤酒500ml（非真实）',price='6.90'):
    path=tmp_path/'products.csv'
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.writer(f);writer.writerow(HEADERS)
        writer.writerow([shop,'营业中','2026-11-06',name,'在售','100+','无限',price,'7.5','','','2026-11-06 10:00:00','2026-11-06 11:00:00'])
    return path


def test_compatible_product_export_is_idempotent_and_quarantined(tmp_path):
    p=export(tmp_path)
    first=import_product_csv(p,'510104','2026-11-06T11:00:00+08:00',authorized=True)
    assert first['rows_inserted']==1 and first['synthetic_rows']==1
    assert import_product_csv(p,'510104','2026-11-06T11:00:00+08:00',authorized=True)['rows_inserted']==0
    r=rows('SELECT * FROM merchant_export_observations')[0]
    assert r['price_amount']=='6.90' and r['sales_raw']=='100+' and r['qualification']=='merchant_export_unverified'
    for table in ('products','prices','shops','location_channel_confirmations'):
        assert rows('SELECT count(*) n FROM '+table)[0]['n']==0


@pytest.mark.parametrize('code,time,authorized,error',[
    ('510104','2026-11-06T11:00:00+08:00',False,'authorized'),
    ('110101','2026-11-06T11:00:00+08:00',True,'district'),
    ('510104','2026-11-06T11:00:00',True,'timezone'),
])
def test_context_required(tmp_path,code,time,authorized,error):
    with pytest.raises(ValueError,match=error):import_product_csv(export(tmp_path),code,time,authorized=authorized)


def test_order_or_finance_file_is_rejected(tmp_path):
    p=tmp_path/'orders.csv';p.write_text('门店,订单号,结算金额\nA,123,50',encoding='utf-8')
    with pytest.raises(ValueError,match='not_a_campfire_product_export'):
        import_product_csv(p,'510104','2026-11-06T11:00:00+08:00',authorized=True)


def test_conditional_price_not_parsed_as_amount_and_whisky_excluded(tmp_path):
    p=export(tmp_path,name='示例白酒（非真实）',price='券后6.9')
    import_product_csv(p,'510104','2026-11-06T11:00:00+08:00',authorized=True)
    r=rows('SELECT * FROM merchant_export_observations')[0]
    assert r['price_amount'] is None and r['beer_classification']=='non_beer'


def test_api_hides_upstream_demo_rows_by_default(tmp_path):
    from fastapi.testclient import TestClient
    from beer_system.app import app
    import_product_csv(export(tmp_path),'510104','2026-11-06T11:00:00+08:00',authorized=True)
    client=TestClient(app)
    assert client.get('/api/v1/merchant-export-observations').json()['data']==[]
    included=client.get('/api/v1/merchant-export-observations?include_demo=true').json()
    assert len(included['data'])==1 and not included['meta']['qualified_prices']
