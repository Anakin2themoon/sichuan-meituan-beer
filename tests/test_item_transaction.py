from copy import deepcopy
import pytest
from beer_system.item_transaction import ItemLedger, AMOUNTS, validate_quote


def reference():
    # Reference arithmetic only: NOT live data and never written to result/.
    q=dict(province='四川省', city='成都市', sampling_location='测试点', store='测试店',
           name='测试啤酒', variant='常温', target_id='test', quantity=1,
           price_basis='estimated_goods_after_four_discounts', scenario_fingerprint='test',
           source='live_ui', identity_verified=True, scenario_stable=True,
           original_price='80', price='48.9', product_discount='16.1',
           full_reduction_activity='1', coupon='5', red_packet_amount='9')
    q['amount_evidence']={k:dict(capture_id='test',raw_text=k,role='displayed_total') for k in AMOUNTS}
    return q


def test_arithmetic_no_double_count():
    q=reference();q['child_rows']=['折扣商品16.1','商品券5','红包9']
    assert validate_quote(q)['price']=='48.90'


@pytest.mark.parametrize('key',AMOUNTS)
def test_missing_amount_blocks(key):
    q=reference();q[key]=None
    with pytest.raises(ValueError):validate_quote(q)


def test_none_requires_explicit_evidence():
    q=reference();q.update(red_packet_amount='0',price='57.9')
    q['amount_evidence'].pop('red_packet_amount')
    with pytest.raises(ValueError):validate_quote(q)
    q['amount_evidence']['red_packet_amount']=dict(capture_id='test',raw_text='暂无可用红包',role='explicit_none')
    assert validate_quote(q)['red_packet_amount']=='0.00'


def test_reconciliation_and_abnormal_price():
    q=reference();q['price']='49'
    with pytest.raises(ValueError,match='reconciliation'):validate_quote(q)
    q=reference();q['first_bottle_offer']=True
    with pytest.raises(ValueError,match='excluded'):validate_quote(q)


def test_transaction_gate_and_restore(tmp_path):
    ledger=ItemLedger(tmp_path);identity={'store':'测试店','name':'测试啤酒','variant':'常温'}
    empty=dict(item_count=0,capture_id='test',verified_empty=True)
    with pytest.raises(ValueError):ledger.begin(identity,{**empty,'item_count':1})
    ledger.begin(identity,empty);ledger.prepare_add()
    with pytest.raises(ValueError):ledger.begin(identity,empty)
    with pytest.raises(ValueError):ledger.prepare_add()  # crash cannot duplicate addition
    ledger.confirm_added(identity,1,'test');ledger.quote(reference())
    assert not (tmp_path/'逐商品完整报价.csv').exists()
    with pytest.raises(ValueError):ledger.prepare_restore(identity,1,'test',device_allowed=False)
    with pytest.raises(ValueError):ledger.prepare_restore(identity,2,'test',device_allowed=True)
    ledger.prepare_restore(identity,1,'test',device_allowed=True)
    with pytest.raises(ValueError):ledger.restored({**empty,'item_count':1})
    with pytest.raises(ValueError):ledger.begin(identity,empty)
    ledger.restored(empty)
    assert ledger.read()['status']=='complete'
    assert '48.90' in (tmp_path/'逐商品完整报价.csv').read_text(encoding='utf-8-sig')


def test_incomplete_restored_still_blocks_next(tmp_path):
    ledger=ItemLedger(tmp_path);empty=dict(item_count=0,capture_id='test',verified_empty=True)
    ledger.begin({'name':'测试啤酒'},empty);ledger.prepare_add();ledger.confirm_added({'name':'测试啤酒'},1,'test')
    q=deepcopy(reference());q['coupon']=None
    with pytest.raises(ValueError):ledger.quote(q)
    ledger.prepare_restore({'name':'测试啤酒'},1,'test',device_allowed=True);ledger.restored(empty)
    assert ledger.read()['candidate_quote']['coupon'] is None
    with pytest.raises(ValueError):ledger.begin({'name':'下一条'},empty)


def test_multiple_variants_accumulate_without_overwrite_or_retry_duplicate(tmp_path):
    ledger=ItemLedger(tmp_path);empty=dict(item_count=0,capture_id='test',verified_empty=True)
    for variant in ['常温','冰镇']:
        identity={'store':'测试店','name':'测试啤酒','variant':variant}
        ledger.begin(identity,empty);ledger.prepare_add();ledger.confirm_added(identity,1,'test')
        q=reference();q['variant']=variant;ledger.quote(q)
        ledger.prepare_restore(identity,1,'test',device_allowed=True);ledger.restored(empty)
        ledger.export_complete(ledger.read())
    import csv
    rows=list(csv.DictReader((tmp_path/'逐商品完整报价.csv').open(encoding='utf-8-sig')))
    assert len(rows)==2
    assert len(list((tmp_path/'completed_items').glob('*.json')))==2


def test_retry_only_same_restored_item_preserves_failed_evidence(tmp_path):
    ledger=ItemLedger(tmp_path);identity={'name':'测试啤酒','variant':'常温'}
    empty=dict(item_count=0,capture_id='test',verified_empty=True)
    ledger.begin(identity,empty);ledger.prepare_add();ledger.confirm_added(identity,1,'test')
    with pytest.raises(ValueError):ledger.retry_same_item(identity,empty)
    ledger.prepare_restore(identity,1,'test',device_allowed=True);ledger.restored(empty)
    with pytest.raises(ValueError):ledger.retry_same_item({**identity,'variant':'冰镇'},empty)
    ledger.retry_same_item(identity,empty)
    assert ledger.read()['status']=='ready_to_add' and ledger.read()['identity']==identity
    assert len(list((tmp_path/'failed_attempts').glob('*.json')))==1


def test_add_intent_cannot_be_retried_without_empty_cart_readback(tmp_path):
    ledger=ItemLedger(tmp_path);empty=dict(item_count=0,capture_id='test',verified_empty=True)
    identity={'name':'测试商品','variant':'常温'}
    ledger.begin(identity,empty);ledger.prepare_add()
    with pytest.raises(ValueError):ledger.confirm_unapplied_add({**empty,'item_count':1})
    assert ledger.read()['status']=='add_intent_persisted'
    ledger.confirm_unapplied_add(empty)
    assert ledger.read()['status']=='incomplete_restored'
    ledger.retry_same_item(identity,empty)
    assert ledger.read()['status']=='ready_to_add'


def test_minimum_deferral_keeps_null_and_requires_owned_cart_restored(tmp_path):
    ledger=ItemLedger(tmp_path);identity={'store':'测试店','name':'测试商品','variant':'常温'}
    empty=dict(item_count=0,capture_id='test',verified_empty=True)
    ledger.begin(identity,empty);ledger.prepare_add();ledger.confirm_added(identity,1,'test')
    cart={'minimum_order_gap':'35.2','checkout_available':False,'missing':['coupon'],
          'amounts':dict(original_price='18',price='9.8',product_discount='8.2',full_reduction_activity=None,coupon=None,red_packet_amount=None)}
    state=ledger.read();state['cart_readback']=cart;ledger.save(state)
    record={**identity,**cart['amounts'],'target_id':'test','quantity':1,'amount_evidence':{'original_price':{'capture_id':'test'}}}
    with pytest.raises(ValueError):ledger.defer_below_minimum(record)
    ledger.prepare_restore(identity,1,'test',device_allowed=True);ledger.restored(empty)
    with pytest.raises(ValueError):ledger.defer_below_minimum({**record,'coupon':'0'})
    ledger.defer_below_minimum(record)
    assert ledger.read()['status']=='deferred_below_minimum'
    assert not (tmp_path/'逐商品完整报价.csv').exists()
    archive=list((tmp_path/'deferred_items').glob('*.json'))
    import json
    assert len(archive)==1 and json.loads(archive[0].read_text(encoding='utf-8'))['deferred_record']['coupon'] is None
    ledger.begin({**identity,'variant':'冰镇'},empty)
    assert ledger.read()['status']=='ready_to_add'
