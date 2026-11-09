"""Evidence-only promotion summaries; advertised face values never become payments."""
import json
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

PROMOTION_FIELDS = ['product_discount', 'full_reduction_activity', 'coupon', 'red_packet_amount']
DETAIL_FIELDS = ['target_id', 'observation_id', 'evidence_id', 'fetched_at', 'promotion_type',
                 'raw_text', 'threshold', 'face_amount', 'scope', 'verification_status']
BACKLOG_FIELDS = ['target_id', 'observation_id', 'stage', 'missing_fields', 'reason', 'status', 'evidence_id']


def missing(value):
    return value is None or value == '' or value == 'NULL'


def csv_value(value):
    if missing(value):
        return 'NULL'
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, separators=(',', ':'))
    return value


def decimal_amount(value):
    if missing(value):
        return None
    try:
        number = Decimal(str(value))
        return number if number.is_finite() and number >= 0 else None
    except InvalidOperation:
        return None


def visible_rules(texts):
    """Only explicit labeled advertisements; eligibility and stacking stay unknown."""
    activities, coupons, details = [], [], []
    for text in dict.fromkeys(texts):
        if len(text) > 300:
            continue
        pairs = re.findall(r'满\s*(\d+(?:\.\d{1,2})?)\s*(?:元)?\s*减\s*(\d+(?:\.\d{1,2})?)', text)
        is_coupon = '券' in text
        is_store_reduction = any(label in text for label in ('全店满减','全店活动','店铺满减'))
        for threshold, face in pairs:
            rule = dict(threshold=threshold, reduction=face, scope='visible_rule_scope_unverified',
                        status='observed_not_verified', raw_text=text)
            if is_coupon:coupons.append(rule)
            elif is_store_reduction:activities.append(rule)
            details.append(dict(promotion_type='coupon' if is_coupon else 'full_reduction' if is_store_reduction else 'threshold_offer_unclassified',
                raw_text=text, threshold=threshold, face_amount=face,
                scope=rule['scope'], verification_status='observed_not_verified'))
        # Preserve wallet/maximum/conditional ads as candidates, never actual deductions.
        if ('红包' in text or is_coupon) and not pairs:
            details.append(dict(promotion_type='red_packet' if '红包' in text else 'coupon',
                raw_text=text, threshold=None, face_amount=None,
                scope='unknown', verification_status='observed_not_verified'))
            if is_coupon and '红包' not in text:
                coupons.append(dict(raw_text=text, status='observed_not_verified', scope='unknown'))
    return activities or None, coupons or None, details


def store_header_rules(xml):
    """Observed store-header clusters: ￥2 + 全店满35可用, never nearby product amounts.

    Smallest ancestors must contain exactly one threshold and one face amount.
    A claim control is evidence of an advertised coupon, not a claim action.
    """
    from .flash_store_menu import product_menu_scope
    from .native_poi import visible_nodes
    import xml.etree.ElementTree as ET
    root=ET.fromstring(xml)
    scope=product_menu_scope(xml)
    if scope is None:return None,None,[]
    def rectangle(node):
        return tuple(map(int,re.findall(r'-?\d+',node.get('bounds',''))))
    bounds=rectangle(scope)
    if len(bounds)!=4:return None,None,[]
    def outside(node):
        r=rectangle(node)
        return len(r)==4 and not (bounds[0]<=r[0]<=r[2]<=bounds[2] and bounds[1]<=r[1]<=r[3]<=bounds[3])
    nodes=[n for n in visible_nodes(root) if n.get('text') and outside(n)]
    activities,coupons,details=visible_rules([n.get('text') for n in nodes])
    activities,coupons=activities or [],coupons or []
    parents={c:p for p in root.iter() for c in p}
    amount=r'\d+(?:\.\d{1,2})?'
    threshold_pattern=r'全店满('+amount+r')可用'
    for node in nodes:
        threshold=re.fullmatch(threshold_pattern,node.get('text',''))
        full_reduction=node.get('text')=='全店满减'
        if not threshold and not full_reduction:continue
        ancestor=node
        for _ in range(4):
            ancestor=parents.get(ancestor)
            if ancestor is None:break
            texts=[n.get('text').strip() for n in visible_nodes(ancestor) if n.get('text') and outside(n)]
            thresholds=[re.fullmatch(threshold_pattern,t) for t in texts]
            thresholds=[t for t in thresholds if t]
            amounts=[re.fullmatch(r'[￥¥]\s*('+amount+r')',t) for t in texts]
            amounts=[m for m in amounts if m]
            if threshold and len(thresholds)==1 and len(amounts)==1 and len(texts)<=4:
                # Preserve a visible sharing/claim condition from the same coupon,
                # never from its neighboring card.
                outer=parents.get(ancestor)
                if outer is not None:
                    expanded=[n.get('text').strip() for n in visible_nodes(outer) if n.get('text') and outside(n)]
                    if len(expanded)<=5 and sum(bool(re.fullmatch(threshold_pattern,t)) for t in expanded)==1:
                        texts=expanded
                raw=' | '.join(texts)
                face=amounts[0].group(1)
                rule=dict(threshold=threshold.group(1),face_amount=face,reduction=face,scope='store_order',
                          status='observed_not_verified',raw_text=raw,basis='observed_store_header_coupon_cluster')
                rule['claim_requirement']='share_to_claim' if any('分享领' in t for t in texts) else 'claim_or_eligibility_unverified'
                coupons.append(rule)
                details.append(dict(promotion_type='coupon',raw_text=raw,threshold=rule['threshold'],face_amount=face,
                                    scope='store_order',verification_status='observed_not_verified'))
                break
            pairs=[re.fullmatch(r'('+amount+r')减('+amount+r')',t) for t in texts]
            pairs=[p for p in pairs if p]
            if full_reduction and len(pairs)==1 and len(texts)<=4:
                pair=pairs[0];raw=' | '.join(texts)
                rule=dict(threshold=pair.group(1),reduction=pair.group(2),scope='store_order',
                          status='observed_not_verified',raw_text=raw)
                activities.append(rule)
                details.append(dict(promotion_type='full_reduction',raw_text=raw,threshold=pair.group(1),
                    face_amount=pair.group(2),scope='store_order',verification_status='observed_not_verified'))
                break
    # Header and footer can repeat the same rule. Keep explicit store scope when present.
    unique={}
    for rule in activities:
        key=(rule.get('threshold'),rule.get('reduction'))
        if key not in unique or rule['scope']=='store_order':unique[key]=rule
    classified={(r.get('threshold'),r.get('reduction')) for r in list(unique.values())+coupons if r.get('threshold')}
    details=[d for d in details if not (d['promotion_type']=='threshold_offer_unclassified'
             and (d.get('threshold'),d.get('face_amount')) in classified)]
    return list(unique.values()) or None,coupons or None,details


def promotion_summary(row, capture_cache=None):
    """No current-evidence promotion -> NULL, not zero or a historical backfill."""
    cache = capture_cache if capture_cache is not None else {}
    result = dict.fromkeys(PROMOTION_FIELDS)
    evidence_id = row.get('evidence_id', '')
    key = str(evidence_id)
    details = []
    if key not in cache:
        cache[key] = (None, None, [])
        # A plain local filename only; never follow a supplied path out of captures.
        if re.fullmatch(r'[a-zA-Z0-9_-]+', key):
            from .settings import ROOT
            from .flash_store_menu import checked_menu
            try:
                xml, metadata = checked_menu(ROOT / 'data' / 'captures' / (key+'.xml'),
                    {'flash_liquor_store_entry', 'flash_liquor_menu_scroll', 'flash_liquor_menu_category'})
                cache[key] = store_header_rules(xml)
            except (ValueError, OSError, KeyError):
                pass  # Keep NULL. The primary price/source gate remains authoritative.
    activities, coupons, raw_details = cache[key]
    result.update(full_reduction_activity=activities, coupon=coupons)
    original, price = decimal_amount(row.get('original_price')), decimal_amount(row.get('price'))
    if original is not None and price is not None and original >= price:
        result['product_discount'] = format(original-price, '.2f')
    for item in raw_details:
        details.append({**{k: row.get(k) for k in ('target_id', 'observation_id', 'evidence_id', 'fetched_at')}, **item})
    # No checkout evidence is collected by this adapter, so red_packet_amount stays unknown.
    pending = []
    for field in PROMOTION_FIELDS:
        if missing(result[field]):
            pending.append(dict(target_id=row.get('target_id'), observation_id=row.get('observation_id'),
                stage=field, missing_fields=field, reason='not_visible_or_eligibility_unverified',
                status='unavailable_in_current_view', evidence_id=evidence_id))
    return result, details, pending
