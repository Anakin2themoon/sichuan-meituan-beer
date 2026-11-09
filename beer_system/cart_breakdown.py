"""Observed Android cart parent totals; missing rows remain unknown.

This reader does not choose coupons, calculate missing totals or press checkout.
"""
import re
import xml.etree.ElementTree as ET
from datetime import datetime
from .evidence import read_capture
from .probe import block_reason

LABELS = {'original_price':'商品总价','product_discount':'商品优惠',
          'full_reduction_activity':'满减活动','coupon':'优惠券','red_packet_amount':'红包'}
MONEY = re.compile(r'^\s*-?[￥¥]\s*(\d+(?:\.\d{1,2})?)\s*$')


def texts(node):
    return [(n.get('text') or '').strip() for n in node.iter() if (n.get('text') or '').strip()]


def parse_cart_breakdown(xml, capture_id):
    if block_reason(xml):
        raise ValueError('blocked_cart_capture')
    root=ET.fromstring(xml)
    parents={c:p for p in root.iter() for c in p}
    # Scope to the smallest observed overlay containing cart selection and totals.
    anchors=[n for n in root.iter() if re.fullmatch(r'\(共\d+件商品\)',n.get('text',''))]
    if len(anchors)!=1:
        raise ValueError('cart_overlay_not_unique')
    scope=anchors[0]
    while '商品总价' not in texts(scope):
        if scope not in parents:raise ValueError('cart_total_not_visible')
        scope=parents[scope]
    if any(t in texts(scope) for t in ['立即购买','加入购物车']):
        raise ValueError('cart_overlay_scope_ambiguous')
    result={key:None for key in [*LABELS,'price']}
    evidence={}
    for key,label in LABELS.items():
        # Expanded red-packet child may repeat the label. Only the parent line
        # nearest the total is accepted; duplicated distinct total rows hold.
        candidates=[]
        for node in scope.iter():
            if node.get('text')!=label:continue
            row=node
            while row is not scope:
                raw=texts(row);amounts=[MONEY.fullmatch(t) for t in raw]
                amounts=[m.group(1) for m in amounts if m]
                if amounts:
                    if len(amounts)==1 and len(raw)==2:
                        candidates.append((amounts[0],raw))
                    break
                row=parents[row]
        # Parent and expanded child can have the same label and same amount.
        # Keep one amount, never sum. Distinct amounts are ambiguous.
        unique={v for v,_ in candidates}
        if len(unique)==1:
            result[key]=next(iter(unique))
            evidence[key]={'capture_id':capture_id,'raw_text':' | '.join(candidates[0][1]),'role':'displayed_total'}
    # Footer is separate from the scrollable cart body.
    estimate=[n for n in root.iter() if n.get('text')=='预估券后']
    if len(estimate)==1:
        row=estimate[0]
        while row in parents:
            raw=texts(row)
            if '共减' in raw:
                before=raw[raw.index('预估券后')+1:raw.index('共减')]
                match=MONEY.fullmatch(''.join(before))
                if match:
                    result['price']=match.group(1)
                    evidence['price']={'capture_id':capture_id,'raw_text':'预估券后'+''.join(before),'role':'displayed_total'}
                break
            row=parents[row]
    # Below minimum order the same cart footer shows an ordinary goods total
    # without "预估券后". Read that displayed number, but do not manufacture
    # missing promotion components or label it fully discounted.
    if result['price'] is None:
        savings=[n for n in root.iter() if n.get('text')=='共减']
        if len(savings)==1:
            row=savings[0]
            while row in parents:
                raw=texts(row)
                if '共减' in raw:
                    prefix=''.join(raw[:raw.index('共减')]);match=MONEY.fullmatch(prefix)
                    if match:
                        result['price']=match.group(1)
                        evidence['price']={'capture_id':capture_id,'raw_text':'购物车商品金额'+prefix,'role':'displayed_total'}
                        break
                row=parents[row]
    gaps={m.group(1) for t in texts(root) if (m:=re.fullmatch(r'差[¥￥]?(\d+(?:\.\d{1,2})?)(?:元)?起送',t))}
    return {'amounts':result,'amount_evidence':evidence,
            'missing':[k for k,v in result.items() if v is None],
            'raw_cart_texts':texts(scope),'estimate':len(estimate)==1,
            'minimum_order_gap':next(iter(gaps)) if len(gaps)==1 else None,
            'checkout_available':'去结算' in texts(root) and not gaps}


def verify_unavailable_coupon(before_path, preview_path, after_path, *, store, name, variant):
    """Supplement ONLY an explicit unavailable coupon category, never prices.

    The preview's other discounts/total can differ from the cart estimate. They
    remain a separate scenario and are not copied into this cart quote.
    """
    captures=[read_capture(p) for p in (before_path,preview_path,after_path)]
    xmls=[x for x,_ in captures]; metas=[m for _,m in captures]
    for key in ['device_id','package','app_version','channel']:
        if len({m[key] for m in metas})!=1:raise ValueError('coupon_context_mismatch')
    if any(m.get('action_error') for m in metas):raise ValueError('coupon_capture_action_failed')
    times=[datetime.fromisoformat(m['observed_at']) for m in metas]
    if not 0<=(times[1]-times[0]).total_seconds()<=(times[2]-times[0]).total_seconds()<=300:
        raise ValueError('coupon_context_time_window')
    before=parse_cart_breakdown(xmls[0],before_path.stem)
    after=parse_cart_breakdown(xmls[2],after_path.stem)
    if before['amounts']!=after['amounts'] or before['raw_cart_texts']!=after['raw_cart_texts']:
        raise ValueError('cart_changed_during_coupon_review')
    for cart in (before,after):
        if not all(t in cart['raw_cart_texts'] for t in [name,'规格: '+variant,'(共1件商品)','1']):
            raise ValueError('coupon_cart_identity_mismatch')
    root=ET.fromstring(xmls[1]);raw=texts(root)
    if metas[1]['activity']!='com.sankuai.waimai.bussiness.order.confirm.OrderConfirmActivity':
        raise ValueError('coupon_preview_activity_mismatch')
    variant_match=any(variant in t.removeprefix('规格:').strip().split()
                      for t in raw if t.startswith('规格:'))
    if store not in raw or name not in raw or 'x1' not in raw or not variant_match:
        raise ValueError('coupon_preview_identity_mismatch')
    parents={c:p for p in root.iter() for c in p}
    labels=[n for n in root.iter() if n.get('text')=='店铺券/商品券/配送券']
    if len(labels)!=1:raise ValueError('coupon_category_not_unique')
    row=labels[0]
    while row in parents and '暂无可用' not in texts(row):row=parents[row]
    line=texts(row)
    if line!=['店铺券/商品券/配送券','暂无可用']:
        raise ValueError('coupon_unavailable_not_explicit')
    if after['amounts']['coupon'] is not None:raise ValueError('coupon_already_displayed')
    after['amounts']['coupon']='0.00'
    after['amount_evidence']['coupon']={
        'capture_id':preview_path.stem,'raw_text':'店铺券/商品券/配送券 | 暂无可用',
        'role':'explicit_none','scope':'same_item_unavailable_category_only',
        'before_capture_id':before_path.stem,'after_capture_id':after_path.stem}
    after['missing']=[key for key,value in after['amounts'].items() if value is None]
    after['qualification_notes']=[
        '购物车预估场景；订单预览其他金额未合入',
        '店铺券/商品券/配送券暂无可用；返回前后购物车完全一致',
        '未选择收货地址' if '选择收货地址' in raw else '预览地址已显示，另存原始证据',
        '红包/神券可用性不等于当前订单已应用']
    return after
