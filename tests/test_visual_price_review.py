import pytest
from beer_system.visual_price_review import apply_reviews


@pytest.mark.parametrize('change',[None,'hash','amount','introductory','single_price','same_single_already_paired','missing_original_without_review'])
def test_visual_review_is_bound_to_evidence_and_cannot_override_price_rules(monkeypatch,change):
    monkeypatch.setattr('beer_system.visual_price_review.read_capture',lambda path:('',{'sha256':'x','screenshot_sha256':'s'}))
    raw={'observation_id':'o','evidence_id':'abc123','store':'某酒行（东店）','name':'某啤酒640ml*6瓶',
         'price':'39.90','original_price':'63.00','price_raw':'¥39.9 ¥63'}
    review={'observation_id':'o','evidence_id':'abc123','store':raw['store'],'raw_product_name':raw['name'],
            'price':'39.90','original_price':'63.00','decision':'ordinary_display_verified',
            'pack_total_verified':True,'xml_sha256':'x','screenshot_sha256':'s'}
    if change=='hash':review['screenshot_sha256']='changed'
    if change=='amount':review['price']='29.90'
    if change=='introductory':raw['price_raw']='第1瓶¥39.9'
    if change in {'single_price','missing_original_without_review'}:
        raw['original_price']='';review['original_price']='39.90'
    if change=='single_price':review['original_price_basis']='same_single_unconditional_display'
    if change=='same_single_already_paired':
        raw['original_price']=review['original_price']='39.90'
        review['original_price_basis']='same_single_unconditional_display'
    observed=[{**raw,'price':''}]
    if change and change not in {'single_price','same_single_already_paired'}:
        with pytest.raises(ValueError):apply_reviews(observed,[raw],[review])
        assert observed[0]['price']==''
    else:
        goods,audit=apply_reviews(observed,[raw],[review])
        assert goods[0]['price']=='39.90'
        assert goods[0]['price_semantics']=='visually_verified_unconditional_display'
        assert goods[0]['visual_review_evidence']=='abc123'
        if change=='single_price':assert goods[0]['original_price']=='39.90'
        if change in {'single_price','same_single_already_paired'}:
            assert goods[0]['original_price_basis']=='same_single_unconditional_display'
