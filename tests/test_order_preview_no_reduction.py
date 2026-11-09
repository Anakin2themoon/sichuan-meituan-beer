from pathlib import Path
import xml.etree.ElementTree as ET
import pytest
from beer_system.settings import ROOT
from beer_system.order_preview import parse_order_preview
from beer_system.cart_breakdown import texts

def observed():
    p=ROOT/'data/captures/d2bce4b9099b48b094a0a24010e1341b.xml'
    if not p.exists():pytest.skip('local retail evidence not packaged')
    root=ET.fromstring(p.read_text(encoding='utf-8'));parents={c:p for p in root.iter() for c in p}
    section=next(n for n in root.iter() if n.get('text')=='活动')
    while not {'折扣商品','配送费立减'}<=set(texts(section)):section=parents[section]
    return root,section

def parse(root):
    return parse_order_preview(ET.tostring(root,encoding='unicode'),'local-evidence',
        store='佳佳超市（井研店）',name='【整件】燕京U8 8°P啤酒 500ml*12瓶/箱')

def test_fully_visible_exhaustive_activity_list_proves_no_store_reduction():
    root,_=observed();quote=parse(root)
    assert quote['amounts']['full_reduction_activity']=='0.00'
    assert quote['amount_evidence']['full_reduction_activity']['role']=='complete_expanded_activity_list_no_store_reduction'

@pytest.mark.parametrize('change',['unknown','occluded','subtotal'])
def test_incomplete_or_inconsistent_activity_does_not_fill_zero(change):
    root,section=observed()
    if change=='unknown':ET.SubElement(section,'node',{'text':'其他优惠','bounds':'[100,1600][500,1640]'})
    elif change=='occluded':section.set('bounds','[55,1476][1025,2200]')
    else:
        next(n for n in section.iter() if n.get('text')=='15').set('text','16')
    assert parse(root)['amounts']['full_reduction_activity'] is None
