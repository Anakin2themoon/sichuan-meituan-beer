import pytest
from beer_system.normalizer import classify_beer,get_brand,get_packaging,money,parse_sales,unit_500ml

@pytest.mark.parametrize('name,expected',[
 ('雪花啤酒 500ml×12','beer'),('无醇啤酒 330ml','beer'),('精酿白啤 500ml','beer'),
 ('啤酒鸭','non_beer'),('啤酒杯','non_beer'),('啤酒鱼','non_beer'),('白酒 53度','non_beer'),
 ('啤酒风味饮料','non_beer'),('青岛 500ml','review'),('','unknown')])
def test_classify(name,expected):assert classify_beer(name)==expected


@pytest.mark.parametrize('name,expected',[
    ('骄傲的水珠 冰块杯可乐啤酒食用冰块杯冰杯220g/杯','non_beer'),
    ('啤酒专用食用冰块220g','non_beer'),
    ('雪花啤酒500ml赠冰杯','review'),
    ('鲜啤冰杯500ml','review'),
    ('冰镇雪花啤酒500ml','beer'),
])
def test_ice_accessory_copy_is_not_a_beer_quote(name,expected):
    assert classify_beer(name)==expected

def test_pack_chinese():assert get_packaging('雪花啤酒 500毫升12听')==(500,12,False)
def test_pack_sign():assert get_packaging('青岛啤酒 330ML×6罐')==(330,6,False)
def test_bundle_exclusion():assert get_packaging('精酿啤酒 500ml×6听 组合套餐')==(500,6,True)
def test_unit_price():assert unit_500ml('30.00',500,6)=='5.0000'
def test_unit_price_mixed():assert unit_500ml('30.00',500,6,True) is None
def test_money():assert money('￥39.9 元')=='39.90'
def test_money_negative():assert money('-3') is None
def test_month_plus():
 s=parse_sales('月售100+'); assert s['lower_bound']==100 and s['exact_value'] is None and s['scope']=='unknown'
def test_month_exact():
 s=parse_sales('月售93');assert s['exact_value']==93 and s['lower_bound'] is None

def test_brand():assert get_brand('雪花勇闯天涯啤酒')=='雪花'
