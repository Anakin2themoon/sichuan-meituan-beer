from beer_system.flash_shops import parse_shop_results, shop_page_signature, RESULT_LIST


def test_product_monthly_sales_and_attributes_are_not_store_identity():
    texts=['广告','雪花啤酒450ml*15罐','酒精度:3%vol','麦汁浓度:8°P','保质期:360天',
           '月售2','53分钟','佳佳超市（攀枝花店）','起送 ¥14.9','配送¥1','2.3km']
    xml='<hierarchy><node resource-id="'+RESULT_LIST+'"><node>'
    xml+=''.join('<node text="'+t+'"/>' for t in texts)+'</node></node></hierarchy>'
    cards=parse_shop_results(xml)
    assert len(cards)==1
    assert cards[0]['shop_name_raw']=='佳佳超市（攀枝花店）'
    assert cards[0]['shop_sales_raw'] is None
    assert cards[0]['product_sales_raw']=='月售2'
    other=xml.replace('雪花啤酒450ml*15罐','雪花啤酒500ml*12罐')
    assert parse_shop_results(other)[0]['shop_name_raw']==cards[0]['shop_name_raw']
    assert shop_page_signature(other)!=shop_page_signature(xml)
