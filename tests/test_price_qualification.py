"""Synthetic provenance fixtures stay inside the isolated test database."""
import xml.etree.ElementTree as ET
import pytest
from test_food_live import chain, make_capture
from test_menu_observations import menu_card
from beer_system.food_live import confirm_food_location, register_food_directory
from beer_system.menu_observations import menu_profile
from beer_system.price_qualification import start_session, qualify_visible_offers, save_session_progress
from beer_system.store import rows


def menu_chain(tmp_path,monkeypatch,name='示例啤酒500ml',label=None,selector=False):
    import beer_system.price_qualification as module
    monkeypatch.setattr(module,'ROOT',tmp_path)
    home,poi,location,target=chain(tmp_path,monkeypatch)
    confirmation=confirm_food_location(home,poi,location,target)['confirmation_id']
    shop=register_food_directory(home,confirmation)['shop_ids'][0]
    shop_name=rows('SELECT name FROM shops WHERE id=?',(shop,))[0]['name']
    cfg=menu_profile()
    context=make_capture(tmp_path,monkeypatch,'context','<hierarchy><android.widget.TextView text="'+shop_name+'"/></hierarchy>',
                         'food_menu_context',cfg['menu_activity'],'2026-11-06T12:02:00+08:00')
    session=start_session(context,shop,confirmation)
    xml=menu_card(name,label)
    if selector:xml=xml.replace('增加，已添加0份','选规格')
    page=make_capture(tmp_path,monkeypatch,'offer',xml,'food_menu_page',cfg['menu_activity'],'2026-11-06T12:03:00+08:00')
    return session,page


def test_qualified_offer_preserves_missing_platform_id_and_evidence(tmp_path,monkeypatch):
    session,page=menu_chain(tmp_path,monkeypatch)
    result=qualify_visible_offers(session,page)
    assert result['qualified_visible_offer_prices']==1 and not result['all_variants_verified']
    assert rows('SELECT current_price,confidence FROM prices')==[{'current_price':'3.30','confidence':'observed_local_offer'}]
    assert rows('SELECT source_sku_id FROM products')==[{'source_sku_id':None}]
    assert rows('SELECT evidence_id FROM qualified_price_proofs')[0]['evidence_id']==page.stem
    qualify_visible_offers(session,page)
    assert len(rows('SELECT * FROM prices'))==1


@pytest.mark.parametrize('name,label,selector,expected',[
    ('示例啤酒500ml','新客价',False,'ordinary_display_price_unverified'),
    ('示例啤酒500ml','神券价',False,'ordinary_display_price_unverified'),
    ('示例啤酒500ml',None,True,'variant_selection_required'),
    ('示例啤酒',None,False,'explicit_single_offer_packaging_required'),
    ('示例啤酒500ml混装',None,False,'explicit_single_offer_packaging_required'),
])
def test_ambiguous_or_conditional_offer_cannot_be_promoted(tmp_path,monkeypatch,name,label,selector,expected):
    session,page=menu_chain(tmp_path,monkeypatch,name,label,selector)
    result=qualify_visible_offers(session,page)
    assert result['qualified_visible_offer_prices']==0
    assert result['gaps'][0]['reason']==expected
    assert not rows('SELECT * FROM prices')


def test_nonbeer_and_false_completion_never_promoted(tmp_path,monkeypatch):
    session,page=menu_chain(tmp_path,monkeypatch,'示例啤酒鸭500ml')
    assert qualify_visible_offers(session,page)['qualified_visible_offer_prices']==0
    with pytest.raises(ValueError,match='completion_proof'):
        save_session_progress(session,{},status='complete')


def test_page_tampering_fails_before_persistence(tmp_path,monkeypatch):
    session,page=menu_chain(tmp_path,monkeypatch)
    page.write_text('<hierarchy/>',encoding='utf-8')
    with pytest.raises(ValueError,match='sha256_mismatch'):
        qualify_visible_offers(session,page)
    assert not rows('SELECT * FROM prices')
