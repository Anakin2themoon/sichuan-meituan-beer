from beer_system.flash_shops import parse_shop_results


def test_rating_between_name_and_sales_does_not_hide_store():
    xml='''<hierarchy><node resource-id="com.sankuai.meituan:id/ci8" bounds="[0,0][1000,2000]">
    <node bounds="[0,0][1000,800]">
    <node text="酒时送·啤酒·红酒.洋酒（天府广场店）" resource-id="com.sankuai.meituan:id/v5w" bounds="[0,0][700,100]"/>
    <node text="4.8" bounds="[0,100][100,200]"/>
    <node text="月售1000+" bounds="[100,100][300,200]"/>
    <node text="起送 ¥25.8" bounds="[0,200][300,300]"/>
    <node text="免配送费" bounds="[0,300][300,400]"/>
    <node text="商品标题" bounds="[0,400][300,500]"/>
    </node></node></hierarchy>'''
    cards=parse_shop_results(xml)
    assert len(cards)==1
    assert cards[0]['shop_name_raw']=='酒时送·啤酒·红酒.洋酒（天府广场店）'
    assert cards[0]['shop_sales_raw']=='月售1000+'
    assert cards[0]['result_type']=='named_merchant_card'
