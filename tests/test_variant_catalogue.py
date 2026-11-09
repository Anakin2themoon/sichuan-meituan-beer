import pytest
from beer_system.variant_catalogue import plan_combinations


def groups():return [{'name':'容量','declared_count':2,'options':['330ml*1','500ml*1']},
                    {'name':'温度','declared_count':2,'options':['常温','冰镇']}]


def test_every_visible_combination_is_planned_without_claiming_sku_or_price():
    r=plan_combinations(groups())
    assert r['declared_combinations']==4 and len(r['combinations'])==4
    assert {'容量':'500ml*1','温度':'冰镇'} in [x['choices'] for x in r['combinations']]
    assert r['confirmed_skus']==0 and r['qualified_prices']==0


def test_clipped_group_never_becomes_complete():
    g=groups();g[0]['declared_count']=3
    r=plan_combinations(g)
    assert r['status']=='needs_review' and r['combinations']==[]


def test_step_limit_does_not_silently_take_first_few_combinations():
    r=plan_combinations(groups(),limit=3)
    assert r['declared_combinations']==4 and r['combinations']==[] and not r['within_step_limit']


def test_duplicate_labels_or_groups_are_identity_gaps():
    g=groups();g[0]['options']=['500ml','500ml']
    with pytest.raises(ValueError,match='duplicate_variant_option_label'):plan_combinations(g)
    g=groups();g[1]['name']='容量'
    with pytest.raises(ValueError,match='identity_ambiguous'):plan_combinations(g)
