"""Observed native food variant popup. Selected summary is required evidence."""
import json
import xml.etree.ElementTree as ET
from itertools import product
from math import prod
from .menu_observations import menu_profile, texts, price_groups
from .native_poi import visible_nodes
from .probe import block_reason
from .evidence import read_capture, register_capture
from .store import rows, connect, digest
from .price_qualification import session_context


def parse_variant_popup(xml, expected_name, cfg=None):
    cfg=cfg or menu_profile()
    if block_reason(xml):raise ValueError('blocked_variant_capture')
    root=ET.fromstring(xml);parents={c:p for p in root.iter() for c in p}
    summaries=[n for n in visible_nodes(root) if (n.get('text') or '').startswith(cfg['selection_summary_prefix'])]
    if len(summaries)!=1:raise ValueError('variant_selected_summary_not_unique')
    summary=summaries[0];popup=parents.get(summary)
    # Actual popup: title ViewGroup, option FrameLayout, footer ViewGroup.
    while popup is not None:
        children=list(popup)
        if (len(children)==3 and children[1].get('class',children[1].tag)=='android.widget.FrameLayout'
            and expected_name in texts(children[0],cfg)):
            break
        popup=parents.get(popup)
    if popup is None:raise ValueError('observed_variant_popup_structure_missing')
    option_root=list(popup)[1]
    labels=cfg['observed_variant_group_labels']
    candidates=[]
    for n in visible_nodes(option_root):
        children=list(n)
        if children and all(len(list(c))==2 and texts(list(c)[0],cfg) and texts(list(c)[0],cfg)[0] in labels
                            and all(v in labels+[cfg['multi_select_label']] for v in texts(list(c)[0],cfg)) for c in children):
            candidates.append(n)
    if len(candidates)!=1:raise ValueError('variant_group_layout_unknown_or_ambiguous')
    groups=[];seen=set();unhandled=[]
    for container in candidates[0]:
        children=list(container);heading=texts(children[0],cfg);name=heading[0]
        if name in seen:raise ValueError('variant_group_name_ambiguous')
        seen.add(name)
        multi=cfg['multi_select_label'] in heading
        options=[]
        for n in visible_nodes(children[1]):
            if n.get('clickable')=='true':
                values=texts(n,cfg)
                if values:
                    if values[0] in options:raise ValueError('duplicate_variant_option_label')
                    options.append(values[0])
        if not options and not multi:raise ValueError('variant_option_text_missing')
        if multi:unhandled.append(name)
        groups.append({'name':name,'options':options,'multi_select':multi})
    tokens=(summary.get('text') or '').removeprefix(cfg['selection_summary_prefix']).split('、')
    selected={}
    for group in groups:
        if group['multi_select']:continue
        matches=[option for option in group['options'] if option in tokens]
        if len(matches)!=1:raise ValueError('variant_group_selection_not_proven')
        selected[group['name']]=matches[0]
    if len(selected)!=len(set(selected.values())):
        raise ValueError('variant_summary_option_names_ambiguous')
    footer=list(popup)[2];prices=price_groups(footer,parents,cfg)
    if len(prices)!=1:raise ValueError('variant_footer_price_ambiguous')
    values=texts(footer,cfg);semantics='standard_display'
    if any(x in ' '.join(values) for x in cfg['conditional_labels']):semantics='new_customer_display'
    if any(x in ' '.join(values) for x in cfg['excluded_price_labels']):semantics='coupon_or_estimated_not_list_price'
    return {'product_name':expected_name,'groups':groups,'selected':selected,'selected_summary_raw':summary.get('text'),
            'display_price':prices[0][1] if semantics=='standard_display' else None,'price_raw':prices[0][0],
            'price_semantics':semantics,'unhandled_groups':unhandled,
            'all_options_verified':False,'all_variants_verified':False}


def record_variant(session_id,path,expected_name):
    session=session_context(session_id)
    if session['status'] not in {'partial','running'}:raise ValueError('menu_session_not_collecting')
    xml,m=read_capture(path);cfg=menu_profile()
    from datetime import datetime
    context=rows('SELECT device_id FROM evidence WHERE id=?',(session['context_evidence_id'],))[0]
    elapsed=(datetime.fromisoformat(m['observed_at'])-datetime.fromisoformat(session['started_at'])).total_seconds()
    if (m['channel']!='food' or m['package']!=cfg['package_name'] or m['app_version']!=cfg['app_version'] or
        m.get('activity')!=cfg['menu_activity'] or m.get('stage')!='food_variant_inspection' or m.get('action_error') or
        m['device_id']!=context['device_id'] or not 0<=elapsed<=3600):
        raise ValueError('variant_session_context_mismatch')
    if not rows('''SELECT 1 FROM menu_ui_observations WHERE shop_id=? AND location_id=?
                   AND context_evidence_id=? AND product_name=?''',
                (session['shop_id'],session['location_id'],session['context_evidence_id'],expected_name)):
        raise ValueError('variant_product_not_observed_in_menu_session')
    parsed=parse_variant_popup(xml,expected_name,cfg)
    status='needs_review' if parsed['unhandled_groups'] else 'selected_visible_combination'
    with connect() as db:
        register_capture(db,path,m)
        db.execute('''INSERT OR IGNORE INTO menu_variant_inspections VALUES(?,?,?,?,?,?,?,?,?,?,?,?)''',
                   (digest('menu-variant',session_id,path.stem,expected_name),session_id,path.stem,expected_name,
                    json.dumps(parsed['groups'],ensure_ascii=False),json.dumps(parsed['selected'],ensure_ascii=False),
                    parsed['price_raw'],parsed['display_price'],parsed['price_semantics'],status,
                    'multi_select_groups_require_adapter' if parsed['unhandled_groups'] else None,m['observed_at']))
        from .normalizer import classify_beer,get_packaging,get_brand,unit_500ml
        volume,pack,bundle=get_packaging(expected_name+' '+ ' '.join(parsed['selected'].values()))
        if status=='selected_visible_combination' and classify_beer(expected_name)=='beer' and parsed['display_price'] is not None and not bundle:
            choices=json.dumps(parsed['selected'],ensure_ascii=False,sort_keys=True)
            sku=digest('selected-local-offer',session_id,expected_name,choices)
            price=digest('qualified-selected-price',sku,path.stem)
            db.execute('''INSERT OR IGNORE INTO products
                (id,shop_id,source_spu_id,source_sku_id,name,brand,volume_ml,pack_count,is_bundle,category,origin,created_at)
                VALUES(?,?,NULL,NULL,?,?,?,?,0,'beer','live_ui',?)''',
                (sku,session['shop_id'],expected_name,get_brand(expected_name),volume,pack,m['observed_at']))
            db.execute('''INSERT OR IGNORE INTO prices(id,sku_id,location_id,observed_at,current_price,price_per_500ml,origin,confidence)
                          VALUES(?,?,?,?,?,?,'live_ui','observed_local_offer')''',
                       (price,sku,session['location_id'],m['observed_at'],parsed['display_price'],unit_500ml(parsed['display_price'],volume,pack,bundle)))
            db.execute("INSERT OR IGNORE INTO qualified_price_proofs VALUES(?,?,?,?,?,'native_selected_summary','standard_display')",
                       (price,session_id,path.stem,expected_name,choices))
            db.execute("UPDATE shops SET beer_status='visible_beer' WHERE id=?",(session['shop_id'],))
            parsed['qualified_price_id']=price
    return parsed


class NativeFoodVariantAdapter:
    """Uses the menu owner's locked driver, budgets and security snapshots."""
    def __init__(self,owner,expected_name):
        self.owner,self.expected_name=owner,expected_name

    def read(self):
        self.owner.read('food_variant_inspection')
        result=record_variant(self.owner.session,self.owner.ui.last_path,self.expected_name)
        self.owner.progress.setdefault('variant_evidence_ids',[]).append(self.owner.ui.last_path.stem)
        if result.get('qualified_price_id'):
            self.owner.progress['price_ids'].append(result['qualified_price_id'])
        return result

    def choose(self,group,value):
        from .live_address import xpath_literal
        import time
        self.owner.guard_action()
        g,v=xpath_literal(group),xpath_literal(value)
        selector="//*[@class='android.view.ViewGroup' and count(*)=2 and *[1][.//*[@text="+g+"]] and *[2][.//*[@text="+v+"]]]/*[2]//*[@class='android.view.ViewGroup' and @clickable='true' and .//*[@text="+v+"]]"
        elements=self.owner.ui.driver.find_elements('xpath',selector)
        if len(elements)!=1:raise ValueError('variant_option_locator_not_unique')
        elements[0].click()
        time.sleep(4)


def traverse_visible_variants(adapter,limit=16):
    """Adapter.read returns parsed, evidenced selection; never selects a cart control.

    This enumerates only the observed single-choice catalogue. It deliberately
    reports partial even when those choices have all been inspected.
    """
    if not 1<=limit<=100:raise ValueError('variant_combination_limit_requires_1_to_100')
    initial=adapter.read()
    if initial['unhandled_groups']:
        return {'status':'needs_review','reason':'multi_select_groups_require_adapter','observations':[initial]}
    groups=initial['groups']
    if not groups or prod(len(g['options']) for g in groups)>limit:
        return {'status':'needs_review','reason':'visible_variant_combination_budget','observations':[initial]}
    signature=[(g['name'],tuple(g['options'])) for g in groups]
    observations=[]
    for choices in product(*(g['options'] for g in groups)):
        desired=dict(zip((g['name'] for g in groups),choices))
        current=adapter.read()
        for group,value in desired.items():
            if current['selected'].get(group)!=value:
                adapter.choose(group,value)
                current=adapter.read()
                if current['selected'].get(group)!=value:
                    return {'status':'needs_review','reason':'variant_selection_readback_mismatch','observations':observations}
            if [(g['name'],tuple(g['options'])) for g in current['groups']]!=signature:
                return {'status':'needs_review','reason':'dependent_variant_catalogue_changed','observations':observations}
        if current['selected']!=desired:
            return {'status':'needs_review','reason':'variant_final_combination_mismatch','observations':observations}
        observations.append(current)
    return {'status':'partial','reason':'visible_combinations_only','observations':observations,'all_variants_verified':False}
