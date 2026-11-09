import csv
from beer_system.promotion_export import csv_value, visible_rules, promotion_summary, decimal_amount, store_header_rules


def test_unknown_is_null_but_zero_and_observed_empty_list_are_preserved():
    assert [csv_value(v) for v in (None, '', 'NULL', 0, '0.00', [])] == ['NULL', 'NULL', 'NULL', 0, '0.00', '[]']
    assert decimal_amount('NULL') is None and decimal_amount('NaN') is None


def test_coupon_and_full_reduction_are_unverified_rules_not_actual_deductions():
    activities, coupons, details = visible_rules(['全店满减 满99减10', '店铺券 满59减5', '最高20元红包'])
    assert activities[0]['reduction'] == '10' and coupons[0]['reduction'] == '5'
    assert all(d['verification_status'] == 'observed_not_verified' for d in details)
    assert details[-1]['promotion_type'] == 'red_packet' and details[-1]['face_amount'] is None


def test_missing_checkout_never_uses_advertised_red_packet_or_adds_discounts():
    row = dict(target_id='target', observation_id='o', evidence_id='e', price='10.00', original_price='12.00')
    cache = {'e': visible_rules(['全店满减 满99减10', '满59减5优惠券', '最高20元红包'])}
    summary, details, pending = promotion_summary(row, cache)
    assert summary['product_discount'] == '2.00' and summary['red_packet_amount'] is None
    assert row['price'] == '10.00' and len(details) == 3
    assert [r['missing_fields'] for r in pending] == ['red_packet_amount']


def test_rejected_or_unknown_prices_cannot_generate_invented_product_discount():
    for price in ('', None, 'NULL'):
        summary, _, _ = promotion_summary(dict(price=price, original_price='12', evidence_id=''), {'': (None,None,[])})
        assert summary['product_discount'] is None
    summary, _, _ = promotion_summary(dict(price='12', original_price='12', evidence_id=''), {'': (None,None,[])})
    assert summary['product_discount'] == '0.00'


def header_xml(first_amount='￥2'):
    import xml.etree.ElementTree as ET
    root=ET.Element('hierarchy')
    def node(parent,kind,bounds,text=None):
        attrs={'class':kind,'bounds':bounds}
        if text is not None:attrs['text']=text
        return ET.SubElement(parent,'node',attrs)
    for threshold,face,left in [('35',first_amount,20),('79','￥5',450)]:
        group=node(root,'android.view.ViewGroup',f'[{left},600][{left+400},680]')
        if face:node(group,'android.widget.TextView',f'[{left},610][{left+80},660]',face)
        node(group,'android.widget.TextView',f'[{left+90},610][{left+300},660]',f'全店满{threshold}可用')
    group=node(root,'android.view.ViewGroup','[20,690][400,750]')
    node(group,'android.widget.TextView','[20,695][160,740]','全店满减')
    node(group,'android.widget.TextView','[180,695][350,740]','199减10')
    side=node(root,'android.widget.ScrollView','[0,900][200,2206]');side.set('scrollable','true')
    products=node(root,'androidx.recyclerview.widget.RecyclerView','[230,900][1080,2206]')
    group=node(products,'android.view.ViewGroup','[250,1000][1000,1200]')
    node(group,'android.widget.TextView','[260,1010][500,1060]','全店满1可用')
    node(group,'android.widget.TextView','[260,1070][500,1120]','￥100')
    return ET.tostring(root,encoding='unicode')


def test_store_header_coupons_link_only_their_own_amount_and_threshold():
    activities,coupons,details=store_header_rules(header_xml())
    assert [(r['threshold'],r['face_amount']) for r in coupons]==[('35','2'),('79','5')]
    assert [(r['threshold'],r['reduction']) for r in activities]==[('199','10')]
    assert all(r['status']=='observed_not_verified' for r in coupons)
    assert not any(r.get('face_amount')=='100' for r in details)


def test_header_threshold_without_amount_does_not_borrow_adjacent_coupon():
    _,coupons,_=store_header_rules(header_xml(first_amount=''))
    assert [(r['threshold'],r['face_amount']) for r in coupons]==[('79','5')]


def test_unlabeled_threshold_offer_cannot_be_misclassified_as_store_reduction():
    activities,coupons,details=visible_rules(['满25减8','满40减13','满75减14'])
    assert activities is None and coupons is None
    assert all(r['promotion_type']=='threshold_offer_unclassified' for r in details)


def test_share_to_claim_coupon_condition_is_preserved():
    import xml.etree.ElementTree as ET
    root=ET.fromstring(header_xml())
    group=list(root)[0]
    ET.SubElement(group,'node',{'class':'android.widget.TextView','bounds':'[350,610][410,660]','text':'分享领'})
    _,coupons,_=store_header_rules(ET.tostring(root,encoding='unicode'))
    assert coupons[0]['claim_requirement']=='share_to_claim'
    assert '分享领' in coupons[0]['raw_text']
