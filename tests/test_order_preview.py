from pathlib import Path
from copy import deepcopy
import csv
import pytest
from beer_system.settings import ROOT
from beer_system.order_preview import merge_preview_frames,verify_preview_quote
from beer_system.direct_buy_checks import DirectBuyChecks


def actual_quote(second=False):
    ids=(['b30e2c47da004905bf404c93768df661','2cb0c355b7bb451c82a768611086791e'] if second else
         ['c3f508b5b19046319b9d0ed2ffcd7bae','c8d6ef4f241345d19914a3486c6b406f'])
    paths=[ROOT/'data/captures'/(id+'.xml') for id in ids]
    if not all(p.exists() for p in paths):pytest.skip('local UI evidence not packaged')
    return merge_preview_frames(paths,store='酒时送·啤酒·红酒.洋酒（天府广场店）',name='【12罐整箱】比利时福佳白11.7°P 500ml白啤酒')


def test_actual_direct_buy_excludes_shipping_discount_from_goods_discount():
    q=actual_quote();amounts=verify_preview_quote(q)
    assert amounts['price']=='66.00' and amounts['original_price']=='148.00'
    assert amounts['product_discount']=='61.00' and q['extra']['activity_discount']=='71'
    assert amounts['full_reduction_activity']=='2.00' and q['extra']['shipping_discount']=='8'
    assert amounts['coupon']=='9.00' and amounts['red_packet_amount']=='10.00'


def test_missing_or_mixed_delivery_amounts_cannot_pass():
    q=actual_quote();q['amounts']['red_packet_amount']=None;q['missing']=['red_packet_amount']
    with pytest.raises(ValueError,match='missing'):verify_preview_quote(q)
    q=actual_quote();q['amounts']['product_discount']='71'
    with pytest.raises(ValueError):verify_preview_quote(q)


def test_two_independent_equal_default_checks_publish_one_row(tmp_path):
    q=actual_quote();journal=DirectBuyChecks(tmp_path)
    identity={'target_id':'test','store':q['identity']['store'],'name':q['identity']['name'],'sampling_location':'测试点'}
    first={'entry_evidence_id':'check1','default_options':{'温度':'常温'},'quote':q,'return_baseline_verified':True}
    assert journal.record(identity,first)['status']=='pending_recheck'
    assert journal.record(identity,first)['status']=='pending_recheck'
    second=deepcopy(first);second['entry_evidence_id']='check2'
    assert journal.record(identity,second)['status']=='pending_recheck'  # same frame is not a new check
    third=deepcopy(first);third['entry_evidence_id']='check3';third['quote']=actual_quote(second=True)
    result=journal.record(identity,third)
    assert result['status']=='verified_twice'
    rows=list(csv.DictReader((tmp_path/'默认规格直购报价.csv').open(encoding='utf-8-sig')))
    assert len(rows)==1 and rows[0]['price']=='66.00'


def test_default_option_change_requires_another_matching_check(tmp_path):
    q=actual_quote();journal=DirectBuyChecks(tmp_path);identity={'target_id':'test',**q['identity']}
    first={'entry_evidence_id':'one','default_options':{'温度':'常温'},'quote':q,'return_baseline_verified':True}
    journal.record(identity,first)
    second=deepcopy(first);second.update(entry_evidence_id='two',default_options={'温度':'冰镇'});second['quote']=actual_quote(second=True)
    assert journal.record(identity,second)['status']=='pending_recheck'


def test_existing_combination_reads_actual_red_packet_and_rejects_mixed_scenarios():
    ids=['0a3eef02ec4f4ad3a7cef2f3fdc67a86','cf3be39982ff47f28dd4a01aa862898d']
    paths=[ROOT/'data/captures'/(id+'.xml') for id in ids]
    if not all(p.exists() for p in paths):pytest.skip('local UI evidence not packaged')
    kwargs={'store':'酒时送·啤酒·红酒.洋酒（天府广场店）','name':'【6瓶整箱】燕京U8 清爽8°P啤酒 500ml*6瓶/箱'}
    amounts=verify_preview_quote(merge_preview_frames(paths,**kwargs))
    assert amounts['red_packet_amount']=='5.00' and amounts['coupon']=='0.00'
    assert amounts['price']=='28.80' and amounts['product_discount']=='7.20'
    before=ROOT/'data/captures/ce8b43ed841f4ca3ada9374bb94de7ef.xml'
    with pytest.raises(ValueError,match='amount_changed'):
        merge_preview_frames([before,*paths],**kwargs)


def test_ax_text_behind_payment_footer_is_not_a_safe_action():
    from beer_system.order_preview import preview_content_region,preview_text_in_body
    path=ROOT/'data/captures/2b8ec30233ac49a385904978c0eca0c7.xml'
    if not path.exists():pytest.skip('local UI evidence not packaged')
    xml=path.read_text(encoding='utf-8')
    assert preview_content_region(xml)[3]==2023
    assert not preview_text_in_body(xml,'一键使用')
    assert not preview_text_in_body(xml,'活动')
    assert not preview_text_in_body(xml,'极速支付')
    moved=ROOT/'data/captures/2c0352bbae0c421dbb0135d1aac58028.xml'
    assert preview_text_in_body(moved.read_text(encoding='utf-8'),'一键使用')
    assert preview_text_in_body(moved.read_text(encoding='utf-8'),'活动')
