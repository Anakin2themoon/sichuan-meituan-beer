"""Visible variant choices -> bounded inspection plan, never invented SKUs."""
from itertools import product
from math import prod
import json
from .store import rows


def plan_combinations(groups,limit=100):
    if not 1<=limit<=1000:raise ValueError('variant_limit_requires_1_to_1000')
    if not groups:raise ValueError('visible_variant_groups_required')
    names=[];options=[];declared=[]
    for group in groups:
        name=group.get('name');choices=group.get('options');count=group.get('declared_count')
        if not isinstance(name,str) or not name.strip() or name in names:raise ValueError('variant_group_identity_ambiguous')
        if not isinstance(choices,list) or not choices or any(not isinstance(x,str) or not x.strip() for x in choices):
            raise ValueError('variant_options_not_visible')
        if len(set(choices))!=len(choices):raise ValueError('duplicate_variant_option_label')
        if not isinstance(count,int) or isinstance(count,bool) or count<1:raise ValueError('declared_option_count_required')
        names.append(name);options.append(choices);declared.append(count)
    expected=prod(declared);all_visible=all(len(o)==n for o,n in zip(options,declared))
    bounded=prod(map(len,options))<=limit
    combinations=[{'choices':dict(zip(names,values)),'status':'requires_ui_selection_and_price_evidence'}
                  for values in product(*options)] if all_visible and bounded else []
    return {'declared_combinations':expected,'all_options_visible':all_visible,'within_step_limit':bounded,
            'combinations':combinations,'confirmed_skus':0,'qualified_prices':0,
            'status':'inspection_plan' if all_visible and bounded else 'needs_review'}


def retail_variant_plan(session_id,limit=100):
    session=rows('SELECT * FROM retail_ui_sessions WHERE id=?',(session_id,))
    if not session:raise ValueError('unknown_retail_session')
    observations=rows('SELECT * FROM retail_variant_observations WHERE session_id=? ORDER BY observed_at,id',(session_id,))
    catalogues={}
    for item in observations:
        key=item['product_name_raw'];catalogues.setdefault(key,{})
        groups=json.loads(item['groups_json']);signature=json.dumps(groups,ensure_ascii=False,sort_keys=True)
        catalogues[key].setdefault(signature,{'groups':groups,'evidence_ids':[]})['evidence_ids'].append(item['evidence_id'])
    data=[]
    for name,versions in catalogues.items():
        if len(versions)!=1:
            data.append({'product_name_raw':name,'status':'needs_review','reason':'variant_catalogue_changed','confirmed_skus':0})
            continue
        catalogue=next(iter(versions.values()))
        data.append({'product_name_raw':name,**plan_combinations(catalogue['groups'],limit),
                     'evidence_ids':catalogue['evidence_ids'],'channel_verified':False,'location_verified':False})
    return {'session_id':session_id,'data':data,'qualified_prices_created':0,
            'notice':'可见选项组合核查计划；尚需每个组合的选中状态、价格、频道及地址证据。'}
