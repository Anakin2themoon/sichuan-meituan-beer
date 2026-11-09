import pytest
from beer_system.detail_region_worker import menu_scroll_moved


def test_same_product_names_do_not_prove_stationary_viewport():
    view={'signature':['测试啤酒'],'before_signature':['测试啤酒'],'can_scroll_more':False,
          'before_viewport_anchors':{'products':'same-title-at-y1500'},
          'viewport_anchors':{'products':'same-title-at-y1000'}}
    assert menu_scroll_moved(view,'products')
    view['viewport_anchors']['products']='same-title-at-y1500'
    assert not menu_scroll_moved(view,'products')


def test_missing_geometry_cannot_verify_end():
    with pytest.raises(ValueError,match='geometry_evidence_missing'):
        menu_scroll_moved({'signature':['测试啤酒'],'can_scroll_more':False},'products')
