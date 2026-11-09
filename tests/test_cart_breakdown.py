from beer_system.cart_breakdown import parse_cart_breakdown
from pathlib import Path
import pytest
from beer_system.cart_breakdown import verify_unavailable_coupon


def frame(extra=''):
    return '''<hierarchy><node><node text="后台券满109减18"/>
    <node><node><node text="(共1件商品)"/></node>
    <node><node text="商品总价"/><node text="￥43"/></node>
    <node><node><node text="商品优惠"/><node text="-￥7.2"/></node>
    <node><node text="折扣商品"/><node text="-￥7.2"/></node></node>
    <node><node text="满减活动"/><node text="-￥2"/></node>
    <node><node><node text="红包"/><node text="-￥5"/></node>
    <node><node text="红包"/><node text="-￥5"/></node></node>'''+extra+'''</node>
    <node><node text="预估券后"/><node text="¥"/><node text="28"/><node text=".8"/>
    <node text="共减"/><node text="¥"/><node text="14.2"/></node></node></hierarchy>'''


def test_missing_coupon_is_unknown_even_when_other_amounts_balance():
    result=parse_cart_breakdown(frame(),'test')
    assert result['missing']==['coupon']
    assert result['amounts']['coupon'] is None
    assert result['amounts']['price']=='28.8'
    assert result['amounts']['product_discount']=='7.2'
    assert result['amounts']['red_packet_amount']=='5'


def test_coupon_parent_total_is_read_without_adding_child():
    result=parse_cart_breakdown(frame('<node><node text="优惠券"/><node text="-￥3"/></node>'),'test')
    assert not result['missing']
    assert result['amounts']['coupon']=='3'


def test_distinct_duplicate_amounts_are_ambiguous():
    result=parse_cart_breakdown(frame('<node><node text="红包"/><node text="-￥8"/></node>'),'test')
    assert 'red_packet_amount' in result['missing']


def test_below_minimum_goods_total_is_read_without_inventing_discount_components():
    xml='''<hierarchy><node><node text="(共1件商品)"/>
    <node><node text="商品总价"/><node text="￥18"/></node>
    <node><node text="商品优惠"/><node text="-￥8.2"/></node></node>
    <node><node text="¥"/><node text="9"/><node text=".8"/><node text="共减"/><node text="¥"/><node text="8.2"/></node>
    <node text="去凑单"/><node text="差35.2元起送"/></hierarchy>'''
    result=parse_cart_breakdown(xml,'test')
    assert result['amounts']['price']=='9.8' and result['minimum_order_gap']=='35.2'
    assert result['missing']==['full_reduction_activity','coupon','red_packet_amount']
    assert not result['estimate'] and not result['checkout_available']


def review_fixture(monkeypatch, *, available=False, changed=False, stale=False):
    cart=frame('<node text="测试商品"/><node text="规格: 冰镇"/><node text="1"/>')
    preview='<hierarchy><node text="测试店"/><node text="测试商品"/><node text="规格: 冰镇 500ml*6瓶"/><node text="x1"/><node><node text="店铺券/商品券/配送券"/><node text="'+('有可用券' if available else '暂无可用')+'"/></node><node text="选择收货地址"/></hierarchy>'
    metas=[dict(source='live_ui',device_id='test',package='test',app_version='test',channel='flash',
                observed_at=f'2026-11-08T11:{minute}:00+08:00',activity='com.sankuai.waimai.bussiness.order.confirm.OrderConfirmActivity')
           for minute in ['00','01','09' if stale else '02']]
    frames={'before':(cart,metas[0]),'preview':(preview,metas[1]),
            'after':(cart.replace('-￥5','-￥6') if changed else cart,metas[2])}
    monkeypatch.setattr('beer_system.cart_breakdown.read_capture',lambda p:frames[p.stem])
    return [Path(k+'.xml') for k in frames]


def test_explicit_coupon_unavailability_checks_identity_and_cart_stability(monkeypatch):
    paths=review_fixture(monkeypatch)
    result=verify_unavailable_coupon(*paths,store='测试店',name='测试商品',variant='冰镇')
    assert result['amounts']['coupon']=='0.00'
    assert result['amounts']['price']=='28.8'  # no price copied from preview
    assert result['amount_evidence']['coupon']['role']=='explicit_none'
    with pytest.raises(ValueError,match='identity'):
        verify_unavailable_coupon(*paths,store='其他店',name='测试商品',variant='冰镇')


def test_preview_variant_dimensions_can_change_display_order(monkeypatch):
    paths=review_fixture(monkeypatch)
    import beer_system.cart_breakdown as module
    original=module.read_capture
    def read(p):
        xml,meta=original(p)
        if p.stem=='preview':xml=xml.replace('规格: 冰镇 500ml*6瓶','规格: 500ml*6瓶 冰镇')
        return xml,meta
    monkeypatch.setattr(module,'read_capture',read)
    result=verify_unavailable_coupon(*paths,store='测试店',name='测试商品',variant='冰镇')
    assert result['amounts']['coupon']=='0.00'


@pytest.mark.parametrize('options',[{'available':True},{'changed':True},{'stale':True}])
def test_coupon_supplement_holds_on_changed_or_ineligible_context(monkeypatch,options):
    paths=review_fixture(monkeypatch,**options)
    with pytest.raises(ValueError):
        verify_unavailable_coupon(*paths,store='测试店',name='测试商品',variant='冰镇')
