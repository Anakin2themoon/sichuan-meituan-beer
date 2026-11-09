"""Menu observation semantics; synthetic XML is not imported into real reports."""
import xml.etree.ElementTree as ET
import pytest
from beer_system.menu_observations import parse_menu_cards,menu_profile


def menu_card(name="示例冰红茶（非真实）",label=None):
    cfg=menu_profile()
    root=ET.Element("hierarchy")
    card=ET.SubElement(root,cfg["card_class"],{"clickable":"true"})
    ET.SubElement(card,cfg["leaf_class"],{"text":name})
    ET.SubElement(card,cfg["leaf_class"],{"text":"月售10+"})
    price=ET.SubElement(card,"android.view.ViewGroup")
    for value in ("¥","3",".3"):
        ET.SubElement(price,cfg["leaf_class"],{"text":value})
    if label:
        ET.SubElement(price,cfg["leaf_class"],{"text":label})
        ET.SubElement(price,cfg["leaf_class"],{"text":"¥3.8"})
    ET.SubElement(card,"android.view.ViewGroup",{"content-desc":"增加，已添加0份","clickable":"true"})
    return ET.tostring(root,encoding="unicode")


def test_visible_decimal_fragments_are_joined_inside_price_group():
    result=parse_menu_cards(menu_card())[0]
    assert result["primary_display_price"]=="3.30" and result["price_semantics"]=="standard_display"
    assert result["variant_status"]=="not_enumerated"


def test_new_customer_price_does_not_become_unconditional_price():
    result=parse_menu_cards(menu_card(label="新客价"))[0]
    assert result["primary_display_price"]=="3.30" and result["price_semantics"]=="new_customer_display"
    assert result["secondary_prices"]==["¥3.8"]


def test_coupon_after_price_is_not_used_as_display_list_price():
    result=parse_menu_cards(menu_card(label="券后"))[0]
    assert result["primary_display_price"] is None
    assert result["price_semantics"]=="coupon_or_estimated_not_list_price"


def test_beer_dish_is_not_a_beer_sku():
    result=parse_menu_cards(menu_card(name="示例啤酒鸭（非真实）"))[0]
    assert result["beer_classification"]=="non_beer"


def test_validation_page_never_produces_menu_rows():
    with pytest.raises(ValueError,match="blocked_menu_capture"):
        parse_menu_cards('<node text="身份核实"/>')


@pytest.mark.parametrize('first',['月售4000+','¥','23'])
def test_clipped_card_never_uses_sales_or_amount_as_name(first):
    assert parse_menu_cards(menu_card(name=first))==[]


def test_specification_action_is_observed_but_not_a_selected_sku():
    result=parse_menu_cards(menu_card('示例啤酒500ml').replace('增加，已添加0份','选规格'))[0]
    assert not result['direct_add_offer'] and result['variant_status']=='not_enumerated'

