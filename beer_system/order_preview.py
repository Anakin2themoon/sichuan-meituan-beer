"""Default direct-buy order preview amounts; never submit/pay an order.

Activity totals include delivery discounts. Only evidenced goods discounts enter
the four requested columns, with goods/fees/grand-total reconciliation.
"""
from pathlib import Path
from datetime import datetime
import re
import xml.etree.ElementTree as ET
from .cart_breakdown import texts
from .item_transaction import money,AMOUNTS
from .evidence import read_capture

ACTIVITY='com.sankuai.waimai.bussiness.order.confirm.OrderConfirmActivity'
LABELS={'product_discount':'折扣商品','full_reduction_activity':'门店新客立减',
        'coupon':'店铺券/商品券/配送券','red_packet_amount':'红包/神券',
        'shipping_discount':'配送费立减','packaging':'打包费','shipping':'配送费',
        'grand_original':'总价','grand_discount':'共减','activity_discount':'活动'}
FIND_MONEY=re.compile(r'[-−]?[¥￥](\d+(?:\.\d{1,2})?)')


def compact(value):return re.sub(r'\s+','',value)


def preview_content_region(xml):
    """Exclude the observed payment footer, even if AX exposes text behind it."""
    root=ET.fromstring(xml);parents={c:p for p in root.iter() for c in p}
    panes=[n for n in root.iter() if n.get('resource-id')=='com.sankuai.meituan:id/h0o']
    pays=[n for n in root.iter() if n.get('resource-id')=='com.sankuai.meituan:id/p0m']
    if len(panes)!=1 or len(pays)!=1:raise ValueError('preview_body_or_footer_not_unique')
    footer=pays[0]
    while footer in parents and '极速支付' not in texts(footer):footer=parents[footer]
    if '极速支付' not in texts(footer):raise ValueError('preview_payment_footer_unverified')
    def bounds(node):
        value=tuple(map(int,re.findall(r'-?\d+',node.get('bounds',''))))
        if len(value)!=4:raise ValueError('preview_body_bounds_missing')
        return value
    left,top,right,bottom=bounds(panes[0]);footer_top=bounds(footer)[1]
    bottom=min(bottom,footer_top)-8
    if right-left<160 or bottom-top<160:raise ValueError('preview_body_occluded')
    return left,top,right,bottom


def preview_text_in_body(xml,label):
    root=ET.fromstring(xml);nodes=[n for n in root.iter() if n.get('text')==label]
    if len(nodes)!=1:return False
    b=tuple(map(int,re.findall(r'-?\d+',nodes[0].get('bounds',''))));area=preview_content_region(xml)
    return len(b)==4 and area[0]<=b[0]<b[2]<=area[2] and area[1]+8<=b[1]<b[3]<=area[3]-8


def line(root,label):
    parents={c:p for p in root.iter() for c in p}
    matches=[n for n in root.iter() if n.get('text','').strip()==label]
    if len(matches)!=1:return None
    node=matches[0]
    while node in parents:
        values=texts(node);others=(set(LABELS.values())-{label}) & set(values)
        if others:return None
        joined=compact(''.join(values));amounts=FIND_MONEY.findall(joined)
        if amounts or '暂无可用' in values or '免配送费' in values:
            return values,amounts
        node=parents[node]
    return None


def parse_order_preview(xml,capture_id,*,store,name):
    root=ET.fromstring(xml);raw=texts(root)
    if sum(compact(t)==compact(store) for t in raw)!=1:raise ValueError('preview_full_store_mismatch')
    titles=[n for n in root.iter() if compact(n.get('text',''))==compact(name)]
    if len(titles)!=1:raise ValueError('preview_full_product_mismatch')
    parents={c:p for p in root.iter() for c in p};item=titles[0]
    while item in parents:
        values=texts(item)
        if ('1' in values or 'x1' in values) and any('/件' in t for t in values):break
        item=parents[item]
    values=texts(item)
    if ('1' not in values and 'x1' not in values) or any(t in values for t in ['打包费','总价']):
        raise ValueError('preview_single_product_quantity_unverified')
    pairs=re.findall(r'[¥￥](\d+(?:\.\d{1,2})?)/(?:件|瓶|罐|听|箱)',compact(''.join(values)))
    result={k:None for k in AMOUNTS};proof={};extra={}
    if len(pairs)==2:
        result.update(price=pairs[0],original_price=pairs[1])
        for key,value in [('price',pairs[0]),('original_price',pairs[1])]:
            proof[key]={'capture_id':capture_id,'raw_text':' | '.join(values),'role':'displayed_goods_amount'}
    for key,label in LABELS.items():
        found=line(root,label)
        if not found:continue
        row,amounts=found
        if key in {'coupon','red_packet_amount'} and '暂无可用' in row:
            result[key]='0.00';proof[key]={'capture_id':capture_id,'raw_text':' | '.join(row),'role':'explicit_none'}
        elif len(amounts)==1 and key in result:
            result[key]=amounts[0];proof[key]={'capture_id':capture_id,'raw_text':' | '.join(row),'role':'displayed_discount_total'}
        elif key=='shipping':
            if '免配送费' in row:extra.update(shipping='0.00',original_shipping=amounts[0] if amounts else None)
            elif amounts:extra.update(shipping=amounts[-1],original_shipping=amounts[0])
        elif len(amounts)==1:extra[key]=amounts[0]
    pay=[n.get('text','') for n in root.iter() if n.get('resource-id')=='com.sankuai.meituan:id/p0m']
    if len(pay)==1:
        amounts=FIND_MONEY.findall(compact(pay[0]))
        if len(amounts)==1:extra['payable']=amounts[0]
    # A fully exposed finite activity list can explicitly establish that no
    # store reduction was applied. This is not a residual inferred from price.
    if result['full_reduction_activity'] is None and result['product_discount'] is not None and extra.get('shipping_discount') is not None:
        labels=[n for n in root.iter() if n.get('text')=='活动']
        if len(labels)==1:
            section=labels[0]
            while section in parents and not {'折扣商品','配送费立减'}<=set(texts(section)):section=parents[section]
            values=texts(section);allowed={'活动','折扣商品','配送费立减'}
            complete=(all(t in allowed or re.fullmatch(r'[-−¥￥\d.\s]+',t) for t in values)
                and all(values.count(t)==1 for t in allowed)
                and len(FIND_MONEY.findall(compact(''.join(values))))==3)
            boundary=texts(parents[section]) if section in parents else []
            b=tuple(map(int,re.findall(r'\d+',section.get('bounds',''))))
            area=preview_content_region(xml)
            visible=len(b)==4 and area[0]<=b[0]<b[2]<=area[2] and area[1]<=b[1]<b[3]<=area[3]
            if (complete and visible and {'店铺券/商品券/配送券','红包/神券'}<=set(boundary)
                and extra.get('activity_discount') is not None
                and money(extra['activity_discount'])==money(result['product_discount'])+money(extra['shipping_discount'])):
                result['full_reduction_activity']='0.00'
                proof['full_reduction_activity']={'capture_id':capture_id,'raw_text':' | '.join(values),
                    'role':'complete_expanded_activity_list_no_store_reduction'}
    return {'amounts':result,'amount_evidence':proof,'extra':extra,
            'missing':[k for k,v in result.items() if v is None],
            'identity':{'store':store,'name':name,'name_raw':titles[0].get('text'),'quantity':1},
            'capture_id':capture_id,'source':'live_ui'}


def merge_preview_frames(paths,*,store,name):
    frames=[];metas=[]
    for path in paths:
        path=Path(path);xml,meta=read_capture(path)
        if meta['activity']!=ACTIVITY or meta.get('action_error'):raise ValueError('wrong_order_preview_capture')
        frames.append(parse_order_preview(xml,path.stem,store=store,name=name));metas.append(meta)
    if not frames:raise ValueError('preview_frames_required')
    for key in ['device_id','package','app_version']:
        if len({m[key] for m in metas})!=1:raise ValueError('preview_device_context_changed')
    times=[datetime.fromisoformat(m['observed_at']) for m in metas]
    if times!=sorted(times) or (times[-1]-times[0]).total_seconds()>300:raise ValueError('preview_frame_window_exceeded')
    result={'amounts':{k:None for k in AMOUNTS},'amount_evidence':{},'extra':{},'identity':frames[0]['identity'],
            'source':'live_ui','evidence_ids':[f['capture_id'] for f in frames]}
    for frame in frames:
        for key,value in frame['amounts'].items():
            if value is None:continue
            if result['amounts'][key] is not None and money(result['amounts'][key])!=money(value):
                raise ValueError('preview_amount_changed_during_read')
            result['amounts'][key]=value;result['amount_evidence'][key]=frame['amount_evidence'][key]
        for key,value in frame['extra'].items():
            if value is None:continue
            if key in result['extra'] and money(result['extra'][key])!=money(value):
                raise ValueError('preview_fee_or_total_changed_during_read')
            result['extra'][key]=value
    result['missing']=[k for k,v in result['amounts'].items() if v is None]
    return result


def verify_preview_quote(quote):
    if quote['missing']:raise ValueError('preview_amounts_missing:'+','.join(quote['missing']))
    for key in AMOUNTS:
        evidence=quote.get('amount_evidence',{}).get(key,{})
        if evidence.get('capture_id') not in quote.get('evidence_ids',[]) or not evidence.get('raw_text'):
            raise ValueError('preview_amount_evidence_not_bound:'+key)
    a={k:money(v) for k,v in quote['amounts'].items()};e=quote['extra']
    if a['original_price']-sum(a[k] for k in AMOUNTS[2:])!=a['price']:
        raise ValueError('preview_goods_reconciliation_failed')
    required=['packaging','shipping','original_shipping','shipping_discount','grand_original','grand_discount','activity_discount','payable']
    if any(e.get(k) is None for k in required):raise ValueError('preview_fee_breakdown_missing')
    e={k:money(e[k]) for k in required}
    if (e['activity_discount']!=a['product_discount']+a['full_reduction_activity']+e['shipping_discount']
        or e['original_shipping']-e['shipping_discount']!=e['shipping']
        or a['price']+e['packaging']+e['shipping']!=e['payable']
        or a['original_price']+e['packaging']+e['original_shipping']!=e['grand_original']
        or e['grand_original']-e['grand_discount']!=e['payable']
        or e['activity_discount']+a['coupon']+a['red_packet_amount']!=e['grand_discount']):
        raise ValueError('preview_goods_and_delivery_reconciliation_failed')
    if a['price']<1:raise ValueError('preview_abnormal_low_price')
    return {k:format(v,'.2f') for k,v in a.items()}
