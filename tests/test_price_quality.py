import pytest
from beer_system.price_quality import screen_price


@pytest.mark.parametrize('price,original,semantics,raw,reason',[
    ('0.10','8','quantity_limited_display','第1瓶¥0.1','exclusive_or_quantity_offer'),
    ('0.01','8','source_unspecified','','abnormally_low_price'),
    ('8','12','source_unspecified','新客专享8元','exclusive_or_quantity_offer'),
    ('29.9','36','quantity_limited_display','前2件','exclusive_or_quantity_offer'),
    ('40.5','59.8','multi_buy_unit_display','买2件','exclusive_or_quantity_offer'),
    ('5','100','source_unspecified','','abnormal_discount_ratio'),
    ('12','8','source_unspecified','','original_below_discount_price'),
    (None,'8','source_unspecified','','price_missing_or_invalid'),
    ('8','12','source_unspecified','首听特价','exclusive_or_quantity_offer'),
    ('8','12','source_unspecified','领券后8元','exclusive_or_quantity_offer'),
    ('8','12','source_unspecified','第二瓶优惠','exclusive_or_quantity_offer'),
    ('24.9','36','delivery_display_unverified','','exclusive_or_quantity_offer'),
])
def test_bad_and_introductory_offers_do_not_enter_primary_data(price,original,semantics,raw,reason):
    result=screen_price(price,original,semantics,raw)
    assert not result['include'] and reason in result['reasons']


def test_regular_discount_and_equal_price_are_preserved():
    assert screen_price('24.90','36.00')['include']
    assert screen_price('12','12')['include']
    assert not screen_price('0.10','0.10')['include']
