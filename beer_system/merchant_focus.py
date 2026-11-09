"""Prioritise alcohol retail without claiming that a name proves exclusivity."""
import json
from .settings import ROOT


def focus_policy():
    return json.loads((ROOT/'config/alcohol_retail_focus.json').read_text(encoding='utf-8'))


def beer_scope_policy():
    return json.loads((ROOT/'config/beer_collection_scope.json').read_text(encoding='utf-8'))


def merchant_priority(name):
    kind=classify_merchant(name)['classification']
    if kind.startswith('alcohol_retail'):return 0,'alcohol_retail'
    if kind=='mixed_retail_excluded':return 1,'supermarket_or_convenience'
    if kind=='restaurant_excluded':return 2,'restaurant'
    return 3,'unclassified'


def merchant_scope_allows(name,scope='specialist'):
    if scope=='specialist':return classify_merchant(name)['include_candidate']
    if scope=='beer_all_merchants':return bool(name and name.strip())
    raise ValueError('unknown_merchant_collection_scope')


def classify_merchant(name, category_raw=None):
    cfg=focus_policy();text=' '.join((name or '').split()).casefold()
    category=(category_raw or '').strip()
    def matches(key):return [word for word in cfg[key] if word.casefold() in text]
    result={'classification':'needs_review','include_candidate':False,'only_alcohol_verified':False,
            'basis':[],'policy_version':cfg['version']}
    if hits:=matches('restaurant_terms'):
        return {**result,'classification':'restaurant_excluded','basis':hits}
    if hits:=matches('mixed_retail_terms'):
        return {**result,'classification':'mixed_retail_excluded','basis':hits}
    if category in cfg['specialist_categories']:
        return {**result,'classification':'alcohol_retail_category','include_candidate':True,'basis':[category]}
    if hits:=matches('specialist_terms'):
        return {**result,'classification':'alcohol_retail_name_candidate','include_candidate':True,'basis':hits}
    if hits:=matches('uncertain_terms'):
        return {**result,'basis':hits}
    return result
