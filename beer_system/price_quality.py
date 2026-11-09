"""Business price screening: exclusive introductory/unit deals are not core data."""
import json
import re
from decimal import Decimal,InvalidOperation
from .settings import ROOT


def policy():
    return json.loads((ROOT/'config/price_quality.json').read_text(encoding='utf-8'))


def screen_price(price,original_price,semantics='source_unspecified',raw='',name=''):
    cfg=policy();reasons=[]
    text=(str(raw or '')+' '+str(name or '')).replace('space','')
    if semantics in cfg['excluded_semantics'] or any(x in text for x in cfg['exclusive_labels']) or re.search(r'(?:第|前|买)\s*\d+\s*(?:瓶|罐|听|件|桶)',text):
        reasons.append('exclusive_or_quantity_offer')
    def amount(value):
        if value is None:return None
        try:
            number=Decimal(str(value))
            return number if number.is_finite() and number>=0 else None
        except InvalidOperation:return None
    current=amount(price);original=amount(original_price)
    if current is None:reasons.append('price_missing_or_invalid')
    elif current<Decimal(cfg['minimum_price_yuan']):reasons.append('abnormally_low_price')
    if original is None and cfg['require_original_price']:reasons.append('original_price_missing')
    if current is not None and original is not None:
        if original<current:reasons.append('original_below_discount_price')
        elif original>0 and current/original<Decimal(cfg['minimum_discount_ratio']):reasons.append('abnormal_discount_ratio')
    return {'include':not reasons,'reasons':reasons,'rule_version':cfg['version'],
            'universal_discount_verified':False}
