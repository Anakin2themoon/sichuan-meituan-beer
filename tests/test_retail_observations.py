"""Synthetic transport contracts in isolated pytest DBs, never live reports."""
import hashlib
import json
import xml.etree.ElementTree as ET
import pytest
import beer_system.evidence as evidence
from beer_system.retail_observations import (
    profile, display_price, parse_retail_cards, parse_retail_variants,
    parse_retail_header, record_retail_pages,
)
from beer_system.store import rows


def leaf(parent,value,**attrs):
    return ET.SubElement(parent,"android.widget.TextView",{"text":value,**attrs})


def header():
    root=ET.Element("hierarchy");group=ET.SubElement(root,"android.view.ViewGroup")
    for value in ("示例酒铺（非真实）","综合分","4.5","月售","1000+","美团专送","37分钟","商家服务水平"):
        leaf(group,value)
    return ET.tostring(root,encoding="unicode")


def test_observed_header_without_delivery_keeps_delivery_unknown():
    root=ET.fromstring(header())
    for group in root.iter():
        for child in list(group):
            if child.get('text') in ('美团专送','37分钟'):group.remove(child)
    parsed=parse_retail_header(ET.tostring(root,encoding='unicode'))
    assert parsed['shop_name_raw']=='示例酒铺（非真实）'
    assert parsed['shop_sales_raw']=='月售1000+' and parsed['delivery_raw'] is None
    for group in root.iter():
        for child in list(group):
            if child.get('text')=='商家服务水平':group.remove(child)
    compact=parse_retail_header(ET.tostring(root,encoding='unicode'))
    assert compact['shop_name_raw']==parsed['shop_name_raw'] and compact['delivery_raw'] is None
    for node in root.iter():
        if node.get('text')=='月售':node.set('text','未知销量')
    with pytest.raises(ValueError,match='header_unverified'):
        parse_retail_header(ET.tostring(root,encoding='unicode'))


def test_header_identity_prefix_survives_observed_service_feature_decorations():
    root=ET.fromstring(header());group=list(root)[0]
    for node in group:
        if node.get('text')=='商家服务水平':node.set('text','商家特色')
    leaf(group,'点评收录10年')
    parsed=parse_retail_header(ET.tostring(root,encoding='unicode'))
    assert parsed['shop_name_raw']=='示例酒铺（非真实）' and parsed['delivery_raw']=='美团专送 | 37分钟'
    for node in group:
        if node.get('text')=='37分钟':node.set('text','未知配送')
    with pytest.raises(ValueError,match='header_unverified'):parse_retail_header(ET.tostring(root,encoding='unicode'))


def test_compact_header_requires_unique_identity_and_preserves_richer_ancestor():
    root=ET.Element('hierarchy');outer=ET.SubElement(root,'android.view.ViewGroup')
    compact=ET.SubElement(outer,'android.view.ViewGroup')
    for value in ('测试分店','综合分','5.0','月售','300+'):
        leaf(compact,value)
    assert parse_retail_header(ET.tostring(root,encoding='unicode'))['delivery_raw'] is None
    leaf(outer,'美团专送');leaf(outer,'30分钟')
    assert parse_retail_header(ET.tostring(root,encoding='unicode'))['delivery_raw']=='美团专送 | 30分钟'
    other=ET.SubElement(root,'android.view.ViewGroup')
    for value in ('另一分店','综合分','5.0','月售','300+'):
        leaf(other,value)
    with pytest.raises(ValueError,match='header_unverified'):
        parse_retail_header(ET.tostring(root,encoding='unicode'))


def menu():
    root=ET.Element("hierarchy");listing=ET.SubElement(root,"androidx.recyclerview.widget.RecyclerView")
    card=ET.SubElement(listing,"android.widget.FrameLayout")
    for value in ("示例啤酒500ml（非真实）","月售100+","满50减10","前4件¥6.9/件","¥7.5","每罐¥6.9","选规格"):
        leaf(card,value)
    card=ET.SubElement(listing,"android.widget.FrameLayout")
    leaf(card,"示例啤酒500ml*4（非真实）");leaf(card,"酒精度:4.1%vol")
    return ET.tostring(root,encoding="unicode")


def variant(option_count=2):
    root=ET.Element("hierarchy")
    leaf(root,"示例啤酒500ml（非真实）");leaf(root,"前4件¥6.9/件　¥7.5")
    for name,options in (("规格 (1)",["500ml*1"]),(f"温度 ({option_count})",["常温","冰镇"])):
        group=ET.SubElement(root,"android.view.ViewGroup");leaf(group,name)
        for value in options:leaf(group,value,selected="false")
    for value in ("购买数量","仅剩1件","1","加入购物车"):leaf(root,value)
    return ET.tostring(root,encoding="unicode")


def capture(tmp_path,monkeypatch,name,xml,stage,time="2026-11-06T12:01:00+08:00"):
    monkeypatch.setattr(evidence,"ROOT",tmp_path)
    folder=tmp_path/"data"/"captures";folder.mkdir(parents=True,exist_ok=True)
    path=folder/(name+".xml");path.write_bytes(xml.encode());path.with_suffix(".png").write_bytes(b"\x89PNG\r\n\x1a\nsynthetic")
    cfg=profile()
    m={"source":"live_ui","channel":"food","stage":stage,"activity":cfg["activity"],
       "package":cfg["package_name"],"app_version":cfg["app_version"],"device_id":"synthetic-test-device",
       "observed_at":time,"blocked":False,"sha256":hashlib.sha256(xml.encode()).hexdigest()}
    path.with_suffix(".json").write_text(json.dumps(m),encoding="utf-8")
    return path


def chain(tmp_path,monkeypatch):
    context=capture(tmp_path,monkeypatch,"header",header(),"beer_store_menu_entry","2026-11-06T12:00:00+08:00")
    page=capture(tmp_path,monkeypatch,"menu",menu(),"retail_beer_category")
    option=capture(tmp_path,monkeypatch,"variant",variant(),"retail_beer_variant_dialog")
    return context,page,option


def test_header_sales_are_shop_scope_not_rating_or_delivery():
    parsed=parse_retail_header(header())
    assert parsed["shop_sales_raw"]=="月售1000+"
    assert parsed["delivery_raw"]=="美团专送 | 37分钟"


def test_inline_original_pair_and_multi_buy_keep_both_observed_amounts():
    pair=display_price(['¥18\u3000¥22'])
    assert pair['display_price']=='18.00' and pair['secondary_prices']==['¥22']
    limited=display_price(['买3罐¥9.13/罐','¥10.8'])
    assert limited['display_price']=='9.13' and limited['secondary_prices']==['¥10.8']
    assert limited['price_semantics']=='multi_buy_unit_display' and limited['quantity_limit']==3


def test_quantity_price_and_secondary_and_unit_price_are_separate():
    card=parse_retail_cards(menu())[0]
    assert card["display_price"]=="6.90"
    assert card["quantity_limit"]==4 and card["price_unit"]=="件"
    assert card["price_semantics"]=="quantity_limited_display"
    assert card["secondary_prices"]==["¥7.5"]
    assert card["unit_prices"]==["每罐¥6.9"]
    assert card["sales_raw"]=="月售100+"


def test_clipped_unpriced_product_is_kept_as_a_gap():
    card=parse_retail_cards(menu())[1]
    assert card["display_price"] is None and card["price_semantics"]=="unresolved"


def test_hidden_ancestor_does_not_produce_observations():
    root=ET.fromstring(menu());root[0].set("displayed","false")
    assert parse_retail_cards(ET.tostring(root,encoding="unicode"))==[]


@pytest.mark.parametrize("label",["券后","到手价","预估","新客价"])
def test_coupon_or_customer_prices_are_not_assumed_standard(label):
    result=display_price([label,"¥6.9"])
    assert result["display_price"] is None and result["price_semantics"]=="conditional_not_qualified"


def test_unit_price_alone_is_not_the_product_price():
    assert display_price(["每罐¥6.48"])["display_price"] is None


def test_inline_original_is_kept_without_guessing_its_role():
    result=display_price(["前4件¥25.9/件　¥33"])
    assert result["display_price"]=="25.90" and result["secondary_prices"]==["¥33"]
    assert "strikethrough_price" not in result


def test_variant_choices_are_not_platform_sku_ids_or_xml_selected_flags():
    parsed=parse_retail_variants(variant())
    assert parsed["groups"]==[{"name":"规格","declared_count":1,"options":["500ml*1"]},
                              {"name":"温度","declared_count":2,"options":["常温","冰镇"]}]
    assert parsed["all_options_visible"] and parsed["selection_status"]=="not_exposed_in_xml"
    assert parsed["stock_raw"]=="仅剩1件" and "source_sku_id" not in parsed


def test_missing_option_is_not_complete():
    assert not parse_retail_variants(variant(3))["all_options_visible"]


def test_actual_verification_blocks_all_parsers():
    for parser in (parse_retail_header,parse_retail_cards,parse_retail_variants):
        with pytest.raises(ValueError,match="blocked_retail_capture"):
            parser('<node text="身份核实"/>')


def test_review_is_required_and_replay_cannot_create_business_prices(tmp_path,monkeypatch):
    context,page,option=chain(tmp_path,monkeypatch)
    with pytest.raises(ValueError,match="navigation_review_required"):
        record_retail_pages(context,[page,option])
    for _ in range(2):record_retail_pages(context,[page,option],navigation_reviewed=True)
    assert rows("SELECT count(*) n FROM retail_ui_sessions")[0]["n"]==1
    assert rows("SELECT count(*) n FROM retail_ui_observations")[0]["n"]==2
    assert rows("SELECT count(*) n FROM retail_variant_observations")[0]["n"]==1
    for table in ("shops","products","prices","location_channel_confirmations"):
        assert rows("SELECT count(*) n FROM "+table)[0]["n"]==0


@pytest.mark.parametrize("change,error",[
    ({"device_id":"another-device"},"context_unverified"),
    ({"app_version":"unverified-version"},"context_unverified"),
    ({"activity":"unverified.activity"},"context_unverified"),
    ({"action_error":"locator_match_count:0"},"context_unverified"),
    ({"observed_at":"2026-11-06T14:00:00+08:00"},"window_mismatch"),
    ({"observed_at":"2026-11-06T11:59:00+08:00"},"window_mismatch"),
])
def test_page_chain_rejects_drift_and_failed_actions(tmp_path,monkeypatch,change,error):
    context,page,_=chain(tmp_path,monkeypatch)
    m=json.loads(page.with_suffix(".json").read_text());m.update(change)
    page.with_suffix(".json").write_text(json.dumps(m),encoding="utf-8")
    with pytest.raises(ValueError,match=error):
        record_retail_pages(context,[page],navigation_reviewed=True)
    assert rows("SELECT count(*) n FROM retail_ui_sessions")[0]["n"]==0


def test_api_shows_unverified_context_and_dashboard_remains_zero(tmp_path,monkeypatch):
    from fastapi.testclient import TestClient
    from beer_system.app import app
    context,page,option=chain(tmp_path,monkeypatch)
    record_retail_pages(context,[page,option],navigation_reviewed=True)
    client=TestClient(app);payload=client.get('/api/v1/retail-observations').json()
    assert payload["meta"]["qualified_beer_skus"] is False
    assert payload["data"][0]["channel_status"]=="unverified"
    assert any(card["display_price"]=="6.90" for card in payload["data"][0]["cards"])
    assert client.get('/api/v1/dashboard?include_demo=false').json()["data"]["beer_skus"]==0
