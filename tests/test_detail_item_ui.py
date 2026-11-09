from pathlib import Path
import xml.etree.ElementTree as ET
import pytest
from beer_system.settings import ROOT
from beer_system.detail_item_ui import empty_menu_baseline,minus_xpath,cart_identity
from beer_system.flash_store_menu import parse_store_cards


def test_reject_cart_without_matching_item_variant():
    cart={'raw_cart_texts':['测试商品','规格: 常温','(共1件商品)','1']}
    with pytest.raises(ValueError):cart_identity(cart,'测试商品','冰镇')


def test_observed_counter_selects_minus_not_badge_or_plus():
    path=ROOT/'data/captures/8ee6ed8fd8f3440bb0bf210da5fea2d0.xml'
    if not path.exists():pytest.skip('local capture not packaged')
    xml=path.read_text(encoding='utf-8')
    selector=minus_xpath(xml,'【6瓶整箱】燕京U8 清爽8°P啤酒 500ml*6瓶/箱','冰镇')
    node=ET.fromstring(xml).find('.'+selector.removeprefix('/hierarchy'))
    assert node is not None and node.get('bounds')=='[780,1022][906,1148]'


def test_actual_image_price_cannot_hide_first_beer():
    path=ROOT/'data/captures/bec692b21d5a49d6b755a774d637e7b4.xml'
    if not path.exists():pytest.skip('local capture not packaged')
    cards=parse_store_cards(path.read_text(encoding='utf-8'))
    beers=[c for c in cards if c['beer_classification']=='beer']
    assert len(beers)==2 and '1664' in beers[0]['product_name_raw'] and '燕京' in beers[1]['product_name_raw']


def test_variant_image_price_does_not_replace_product_title():
    from beer_system.retail_observations import parse_retail_variants
    path=ROOT/'data/captures/7dd44f6cbb3b432c987594b9ce7a8293.xml'
    if not path.exists():pytest.skip('local capture not packaged')
    dialog=parse_retail_variants(path.read_text(encoding='utf-8'))
    assert dialog['product_name_raw']=='【日本进口】麒麟一番榨无糖啤酒 500ml/罐'
    assert dialog['all_options_visible'] and dialog['groups'][0]['options']==['常温','冰镇']


def test_empty_footer_and_nonempty_cart_are_different():
    path=ROOT/'data/captures/58a468e99bd24d3c88255f555756367d.xml'
    if not path.exists():pytest.skip('local capture not packaged')
    xml=path.read_text(encoding='utf-8');store='酒时送·啤酒·红酒.洋酒（天府广场店）'
    assert empty_menu_baseline(xml,path.stem,store)['verified_empty']
    with pytest.raises(ValueError):empty_menu_baseline(xml.replace('¥25.8起送','预估券后'),path.stem,store)


def test_compact_delivery_footer_is_empty_but_quantity_badge_is_rejected():
    from beer_system.cart_breakdown import texts
    path=ROOT/'data/captures/90eb342944544fdbb981fe918d683161.xml'
    if not path.exists():pytest.skip('local capture not packaged')
    xml=path.read_text(encoding='utf-8');store='酒时送·啤酒·红酒.洋酒（天府广场店）'
    baseline=empty_menu_baseline(xml,path.stem,store)
    assert baseline['raw_footer']==['配送¥2.8','¥25.8起送']
    root=ET.fromstring(xml);parents={c:p for p in root.iter() for c in p}
    footer=next(n for n in root.iter() if n.get('text')=='配送¥2.8')
    while '¥25.8起送' not in texts(footer):footer=parents[footer]
    ET.SubElement(footer,'node',{'text':'1','class':'android.widget.TextView'})
    with pytest.raises(ValueError,match='footer_ambiguous'):
        empty_menu_baseline(ET.tostring(root,encoding='unicode'),'badged',store)
