from beer_system.ocr_price_audit import analyze_region


def test_coupon_header_does_not_contaminate_plain_product_card():
    def line(text,x,y):return {'text':text,'words':[{'text':text,'x':x,'y':y,'width':30,'height':10}]}
    ocr={'lines':[line('满59减10',10,10),line('¥39·9',100,200),line('不参加神券优惠',100,150),
                  line('到手价',100,500)]}
    result=analyze_region(ocr,(50,100,300,400),'39.90')
    assert result['ocr_numeric_readback_matches']
    assert result['ocr_condition_labels']==''
    assert result['ocr_decision']=='requires_human_review_not_price_approval'
    assert '满59' not in result['ocr_card_text']
    rejected=analyze_region(ocr,(50,450,300,600),'27')
    assert rejected['ocr_condition_labels']=='到手价'
    assert rejected['ocr_decision']=='conditional_label_visible_do_not_promote'
