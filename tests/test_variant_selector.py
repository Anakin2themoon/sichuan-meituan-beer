import copy
import xml.etree.ElementTree as ET
import pytest
from beer_system.variant_selector import parse_variant_popup,traverse_visible_variants


def popup(summary='500ml、常温',conditional=False):
    root=ET.Element('hierarchy');p=ET.SubElement(root,'android.view.ViewGroup')
    title=ET.SubElement(p,'android.view.ViewGroup');ET.SubElement(title,'android.widget.TextView',text='示例啤酒')
    frame=ET.SubElement(p,'android.widget.FrameLayout');catalogue=ET.SubElement(frame,'android.view.ViewGroup')
    for name,options in [('份量',['500ml','330ml']),('温度',['常温','冰镇'])]:
        group=ET.SubElement(catalogue,'android.view.ViewGroup');head=ET.SubElement(group,'android.view.ViewGroup')
        ET.SubElement(head,'android.widget.TextView',text=name);body=ET.SubElement(group,'android.view.ViewGroup')
        for option in options:
            node=ET.SubElement(body,'android.view.ViewGroup',clickable='true');ET.SubElement(node,'android.widget.TextView',text=option)
    footer=ET.SubElement(p,'android.view.ViewGroup');ET.SubElement(footer,'android.widget.TextView',text='已选规格：'+summary)
    price=ET.SubElement(footer,'android.view.ViewGroup')
    for text in ['¥','8']+(['神券价'] if conditional else []):ET.SubElement(price,'android.widget.TextView',text=text)
    return ET.tostring(root,encoding='unicode')


def test_summary_confirms_selection_not_selected_false_attributes():
    result=parse_variant_popup(popup(),'示例啤酒')
    assert result['selected']=={'份量':'500ml','温度':'常温'}
    assert result['display_price']=='8.00' and not result['all_options_verified']


def test_coupon_and_missing_group_cannot_become_ordinary_selected_price():
    assert parse_variant_popup(popup(conditional=True),'示例啤酒')['display_price'] is None
    with pytest.raises(ValueError,match='selection_not_proven'):
        parse_variant_popup(popup(summary='500ml'),'示例啤酒')
    with pytest.raises(ValueError,match='popup_structure'):
        parse_variant_popup(popup(),'另一个商品')


class Adapter:
    def __init__(self,fail=False,change=False):
        self.data=parse_variant_popup(popup(),'示例啤酒');self.calls=[];self.fail=fail;self.change=change
    def read(self):return copy.deepcopy(self.data)
    def choose(self,group,value):
        self.calls.append((group,value))
        if not self.fail:self.data['selected'][group]=value
        if self.change:self.data['groups'][0]['options']=['500ml']


def test_all_visible_combinations_are_read_back_but_not_global_completion():
    adapter=Adapter();result=traverse_visible_variants(adapter,4)
    assert result['status']=='partial' and len(result['observations'])==4
    assert len({tuple(sorted(x['selected'].items())) for x in result['observations']})==4
    assert not result['all_variants_verified']


@pytest.mark.parametrize('fail,change,reason',[(True,False,'readback_mismatch'),(False,True,'catalogue_changed')])
def test_selection_failure_or_dependent_choices_stop(fail,change,reason):
    result=traverse_visible_variants(Adapter(fail,change),4)
    assert result['status']=='needs_review' and reason in result['reason']


def test_combination_budget_never_truncates_to_false_complete():
    adapter=Adapter();result=traverse_visible_variants(adapter,3)
    assert result['status']=='needs_review' and not adapter.calls


@pytest.mark.parametrize('conditional',[False,True])
def test_selected_price_persistence_requires_session_product_and_plain_price(tmp_path,monkeypatch,conditional):
    from test_price_qualification import menu_chain
    from test_food_live import make_capture
    from beer_system.price_qualification import record_page
    from beer_system.variant_selector import record_variant
    from beer_system.menu_observations import menu_profile
    from beer_system.store import rows
    session,page=menu_chain(tmp_path,monkeypatch,name='示例啤酒')
    record_page(session,page)
    path=make_capture(tmp_path,monkeypatch,'variant',popup(conditional=conditional),'food_variant_inspection',
                      menu_profile()['menu_activity'],'2026-11-06T12:04:00+08:00')
    result=record_variant(session,path,'示例啤酒')
    if conditional:
        assert 'qualified_price_id' not in result and not rows('SELECT * FROM prices')
    else:
        assert result['qualified_price_id']
        assert rows('SELECT current_price FROM prices')==[{'current_price':'8.00'}]
        assert rows('SELECT selection_basis FROM qualified_price_proofs')==[{'selection_basis':'native_selected_summary'}]
        assert rows('SELECT source_sku_id FROM products')==[{'source_sku_id':None}]
    with pytest.raises(ValueError,match='product_not_observed'):
        record_variant(session,path,'另一个商品')
