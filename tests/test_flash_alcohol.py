import xml.etree.ElementTree as ET
import pytest
from test_food_live import chain,make_capture
from beer_system.food_live import confirm_food_location
from beer_system.flash_alcohol import profile,parse_flash_cards,bind_visible_chengdu,record_flash_page
from beer_system.chengdu_report import build_chengdu_report
from beer_system.store import rows


def feed(label,store='京东酒世界',price='¥space24.9spacesurprisespace¥36',header=True):
    cfg=profile();root=ET.Element('hierarchy')
    if header:ET.SubElement(root,'android.widget.TextView',{'resource-id':cfg['flash_address_id'],'text':label})
    listing=ET.SubElement(root,'androidx.recyclerview.widget.RecyclerView',{'resource-id':cfg['product_list_id']})
    card=ET.SubElement(listing,'android.widget.FrameLayout')
    for key,value in [('product_name_id','燕京U8瓶装啤酒500ml*6'),('store_name_id',store),('price_id',price),('sales_id','月售43'),('delivery_id','免配送费 37分钟')]:
        ET.SubElement(card,'android.widget.TextView',{'resource-id':cfg[key],'text':value})
    return ET.tostring(root,encoding='unicode')


def context(tmp_path,monkeypatch):
    home,poi,location,target=chain(tmp_path,monkeypatch)
    confirm_food_location(home,poi,location,target)
    label=rows('SELECT label FROM locations WHERE id=?',(location,))[0]['label'];cfg=profile()
    main=make_capture(tmp_path,monkeypatch,'main','<hierarchy><android.widget.TextView resource-id="'+cfg['main_address_id']+'" text="成都 · '+label+'"/></hierarchy>',
                     'alcohol_retail_main_home',cfg['main_activity'],'2026-11-06T12:02:00+08:00',channel='flash')
    flash=make_capture(tmp_path,monkeypatch,'flash',feed(label),'alcohol_specialist_category',cfg['directory_activity'],'2026-11-06T12:03:00+08:00',channel='flash')
    return label,main,flash


def test_scoped_fields_and_encoded_price_semantics():
    result=parse_flash_cards(feed('公共点',price='¥space24.9spacedeliveryspace¥36'))[0]
    assert result['store_name_raw']=='京东酒世界' and result['display_amount']=='24.90'
    assert result['secondary_prices']==['36'] and result['price_semantics']=='delivery_display_unverified'
    assert result['original_amount']=='36.00'
    assert result['specialist_candidate']
    assert not result['price_quality']['include']


def test_first_bottle_amount_keeps_quantity_condition():
    result=parse_flash_cards(feed('公共点',price='第space1space瓶space¥space7.8space¥9.8'))[0]
    assert result['display_amount']=='7.80' and result['price_semantics']=='quantity_limited_display'
    assert result['secondary_prices']==['9.8']


@pytest.mark.parametrize('raw,amount,semantics',[
    ('买space2space件space¥space40.5/件spacedeliveryspace¥59.8','40.50','multi_buy_unit_display'),
    ('前space4space瓶space¥space6.9/瓶space¥7.8','6.90','quantity_limited_display'),
    ('第space1space瓶space¥space19.9spacesurprisespace¥27.9','19.90','quantity_limited_display'),
])
def test_real_multi_buy_and_first_n_labels_preserve_condition(raw,amount,semantics):
    result=parse_flash_cards(feed('公共点',price=raw))[0]
    assert result['display_amount']==amount and result['price_semantics']==semantics


def test_city_chain_export_preserves_unknown_fields_and_never_confirms_delivery(tmp_path,monkeypatch):
    label,main,flash=context(tmp_path,monkeypatch)
    binding=bind_visible_chengdu(main,flash)
    assert not binding['delivery_verified']
    result=record_flash_page(binding['city_context_id'],flash)
    assert result['specialist_beer_candidates']==1
    report=build_chengdu_report()
    assert report['snapshot']['product_count']==1
    product=report['snapshot']['products'][0]
    assert product['sku_id'] is None and product['spu_id'] is None and product['image'] is None
    assert product['price']=='24.90' and product['original_price']=='36.00'
    assert product['observation']['price_semantics']=='surprise_display_unverified'
    assert product['observation']['price_raw']=='¥space24.9spacesurprisespace¥36'
    assert report['observations'][0]['region_basis']=='visible_city_address_chain'
    assert not rows("SELECT * FROM location_channel_confirmations WHERE channel='flash'")
    assert not rows('SELECT * FROM prices')


def test_historical_context_block_is_flagged_without_rewriting_observed_price(tmp_path,monkeypatch):
    import json,csv
    from beer_system.store import connect
    from beer_system.evidence import register_capture
    from beer_system.liquor_catalogue import export_liquor_catalogue
    label,main,flash=context(tmp_path,monkeypatch);b=bind_visible_chengdu(main,flash);record_flash_page(b['city_context_id'],flash)
    xml=main.read_text(encoding='utf-8').replace('</hierarchy>',
        '<node resource-id="com.sankuai.meituan:id/child_error_code_view" text="H&#10;4&#10;0&#10;3#historical"/></hierarchy>')
    cfg=profile();legacy=make_capture(tmp_path,monkeypatch,'historical_main',xml,'alcohol_retail_main_home',
        cfg['main_activity'],'2026-11-06T12:02:00+08:00',channel='flash')
    # Isolated legacy database state: older code did not recognise this error.
    metadata=json.loads(legacy.with_suffix('.json').read_text(encoding='utf-8'))
    with connect() as db:
        register_capture(db,legacy,metadata)
        db.execute('UPDATE flash_city_contexts SET main_evidence_id=? WHERE id=?',(legacy.stem,b['city_context_id']))
    out=tmp_path/'review-export';r=export_liquor_catalogue(out)
    with (out/'all_observed_liquor_products.csv').open(encoding='utf-8-sig') as f:items=list(csv.DictReader(f))
    assert len(items)==1 and items[0]['price']=='24.90' and items[0]['original_price']=='36.00'
    assert items[0]['source_review_status']=='review_required'
    assert items[0]['source_review_reasons']=='main:blocked_capture'
    assert r['price_rule_passed_observations_requiring_region_review']==1
    assert r['observations_requiring_region_review']==1


@pytest.mark.parametrize('receipt_change',[None,'stale','wrong_device','future'])
def test_point_only_main_requires_fresh_same_device_native_city_proof(tmp_path,monkeypatch,receipt_change):
    from beer_system.store import connect
    label,main,flash=context(tmp_path,monkeypatch);cfg=profile()
    main=make_capture(tmp_path,monkeypatch,'point_only_main',
        '<hierarchy><android.widget.TextView resource-id="'+cfg['main_address_id']+'" text="'+label+'"/></hierarchy>',
        'alcohol_retail_main_home',cfg['main_activity'],'2026-11-06T12:02:00+08:00',channel='flash')
    with connect() as db:
        if receipt_change=='stale':db.execute("UPDATE location_channel_confirmations SET observed_at='2026-11-06T11:00:00+08:00'")
        if receipt_change=='future':db.execute("UPDATE location_channel_confirmations SET observed_at='2026-11-06T12:10:00+08:00'")
        if receipt_change=='wrong_device':db.execute("UPDATE evidence SET device_id='other-device' WHERE channel='food'")
    if receipt_change:
        with pytest.raises(ValueError,match='city_full_address_label_chain_required'):bind_visible_chengdu(main,flash)
        assert not rows('SELECT * FROM flash_native_city_proofs')
    else:
        b=bind_visible_chengdu(main,flash)
        assert b['city_proof_basis']=='native_food_city_main_flash_same_public_point'
        assert b['native_food_confirmation_id'] and not b['delivery_verified']
        assert len(rows('SELECT * FROM flash_native_city_proofs'))==1
        assert not rows("SELECT * FROM location_channel_confirmations WHERE channel='flash'")
        from beer_system.liquor_catalogue import export_liquor_catalogue
        import csv
        out=tmp_path/'native-proof-export';report=export_liquor_catalogue(out)
        with (out/'region_proofs.csv').open(encoding='utf-8-sig') as handle:proofs=list(csv.DictReader(handle))
        assert report['native_food_city_proof_contexts']==1
        assert proofs[0]['native_food_confirmation_id']==b['native_food_confirmation_id']
        assert proofs[0]['delivery_verified']=='0'


@pytest.mark.parametrize('label,price,original',[
    ('¥space12','12.00','12.00'),('¥8','8.00','8.00'),
    ('第space1space瓶space¥space7.8','7.80',None),
    ('¥space8spacesurprisespace¥8','8.00','8.00'),
])
def test_discount_original_mapping_and_equal_price(label,price,original):
    result=parse_flash_cards(feed('公共点',price=label))[0]
    assert result['display_amount']==price and result['original_amount']==original


def test_collapsed_header_requires_locked_continuation_and_changed_header_stops(tmp_path,monkeypatch):
    label,main,flash=context(tmp_path,monkeypatch);binding=bind_visible_chengdu(main,flash)
    cfg=profile()
    page=make_capture(tmp_path,monkeypatch,'scroll',feed(label,header=False),'flash_alcohol_beer_scroll',cfg['directory_activity'],'2026-11-06T12:04:00+08:00',channel='flash')
    with pytest.raises(ValueError,match='current_address_mismatch'):record_flash_page(binding['city_context_id'],page)
    assert record_flash_page(binding['city_context_id'],page,_locked_scroll_continuation=True)['observed_products']==1
    changed=make_capture(tmp_path,monkeypatch,'changed',feed('其它地点'),'flash_alcohol_beer_scroll',cfg['directory_activity'],'2026-11-06T12:05:00+08:00',channel='flash')
    with pytest.raises(ValueError,match='current_address_mismatch'):
        record_flash_page(binding['city_context_id'],changed,_locked_scroll_continuation=True)


def test_restaurant_in_alcohol_channel_is_still_excluded(tmp_path,monkeypatch):
    label,main,flash=context(tmp_path,monkeypatch);binding=bind_visible_chengdu(main,flash);cfg=profile()
    page=make_capture(tmp_path,monkeypatch,'pub',feed(label,store='精酿啤酒馆'),'flash_alcohol_beer_listing',cfg['directory_activity'],'2026-11-06T12:04:00+08:00',channel='flash')
    record_flash_page(binding['city_context_id'],page)
    assert build_chengdu_report()['snapshot']['products']==[]


def test_city_context_cannot_be_replaced_by_gps_or_other_city(tmp_path,monkeypatch):
    label,main,flash=context(tmp_path,monkeypatch);cfg=profile()
    wrong=make_capture(tmp_path,monkeypatch,'other','<hierarchy><android.widget.TextView resource-id="'+cfg['main_address_id']+'" text="硅谷 · '+label+'"/></hierarchy>',
                      'alcohol_retail_main_home',cfg['main_activity'],'2026-11-06T12:02:00+08:00',channel='flash')
    with pytest.raises(ValueError,match='full_address_label_chain'):bind_visible_chengdu(wrong,flash)
    assert not rows('SELECT * FROM flash_city_contexts')


def test_pre_rule_observations_fail_closed_until_reprocessed(tmp_path,monkeypatch):
    from beer_system.store import connect
    label,main,flash=context(tmp_path,monkeypatch)
    binding=bind_visible_chengdu(main,flash)
    record_flash_page(binding['city_context_id'],flash)
    with connect() as db:db.execute('DELETE FROM flash_price_quality')
    report=build_chengdu_report()
    assert report['snapshot']['products']==[]
    assert 'price_rules_not_reprocessed' in report['price_rejected'][0]['rejection_reasons']
    record_flash_page(binding['city_context_id'],flash)
    assert build_chengdu_report()['snapshot']['product_count']==1


def test_main_header_county_must_match_the_confirmed_location_county(tmp_path,monkeypatch):
    label,main,flash=context(tmp_path,monkeypatch);cfg=profile()
    district=rows('SELECT a.name FROM locations l JOIN areas a ON a.code=l.district_code')[0]['name']
    def main_for(prefix,key):
        return make_capture(tmp_path,monkeypatch,key,'<hierarchy><android.widget.TextView resource-id="'+cfg['main_address_id']+'" text="'+prefix+' · '+label+'"/></hierarchy>',
            'alcohol_retail_main_home',cfg['main_activity'],'2026-11-06T12:02:00+08:00',channel='flash')
    assert bind_visible_chengdu(main_for(district,'county'),flash)['city_code']=='510100'
    with pytest.raises(ValueError,match='full_address_label_chain'):
        bind_visible_chengdu(main_for('其他区县','wrong-county'),flash)
