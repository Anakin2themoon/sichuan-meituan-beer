import json
from scripts.audit_region_samples import audit


def test_sample_queue_prefers_exact_visible_same_city_without_aliasing():
    from beer_system.detail_region_worker import prioritize_sample_sources
    def source(city,store):return {'target':{'city_code':city,'store':store}}
    alias=source('A','歪马送酒商城（仪陇店）')
    wrong_city=source('B','歪马送酒（仪陇店）')
    exact=source('A','歪马送酒（仪陇店）')
    assert prioritize_sample_sources([alias,wrong_city,exact],'A',['歪马送酒（仪陇店）'])==[exact,alias,wrong_city]


def test_sample_audit_detects_tampering_without_modifying_journal(tmp_path):
    folder=tmp_path/'01-test';product=folder/'direct_buy_default/products/item';product.mkdir(parents=True)
    identity={'target_id':'source-1','province':'四川省','city':'测试市','store':'测试店','name':'测试啤酒','sampling_location':'测试点'}
    target={**identity,'city_code':'test-city'}
    run={'region':'测试大区','status':'sample_complete','sample_limit':5,'states':[{'target':target}]}
    (folder/'run.json').write_text(json.dumps(run),encoding='utf-8')
    amounts=dict(zip(('original_price','price','product_discount','full_reduction_activity','coupon','red_packet_amount'),('100','80','10','0','0','10')))
    checks=[{'entry_evidence_id':str(i),'return_baseline_verified':True,'source_context':{'city_code':'test-city'},
             'normalized_amounts':amounts,'default_options':{},'sampling_location':'测试点'} for i in range(2)]
    state={'identity':identity,'status':'verified_twice','checks':checks,'record':amounts}
    path=product/'state.json';path.write_text(json.dumps(state),encoding='utf-8')
    before=path.read_bytes();assert audit(tmp_path)['issues']==[];assert path.read_bytes()==before
    state['record']={**amounts,'price':'79'}
    state['checks'][1]['source_context']['city_code']='other-city'
    path.write_text(json.dumps(state),encoding='utf-8')
    errors=audit(tmp_path)['issues'][0]['errors']
    assert 'check_city_mismatch' in errors and 'goods_amounts_do_not_reconcile' in errors
