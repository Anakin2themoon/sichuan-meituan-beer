"""Observed Android single-item detail/cart adapter, with ownership rollback.

Every operation is guarded and captured. An absent discount is unknown, not zero.
This module never claims offers, applies a combo, submits or pays an order.
"""
from .device_session import connect_device
import hashlib
import json
import os
import re
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from datetime import datetime, timezone
from appium import webdriver
from appium.options.android import UiAutomator2Options
from .device_gate import assert_device_allowed
from .device_lock import device_lock
from .live_address import FoodNativeAddressUI, xpath_literal
from .retail_observations import parse_retail_header, parse_retail_variants
from .cart_breakdown import parse_cart_breakdown, verify_unavailable_coupon, texts
from .item_transaction import ItemLedger, money
from .evidence import read_capture
from .settings import ROOT
from .store import rows
from .variant_selection import option_visual_states
from .flash_store_menu import product_menu_scope,menu_visible_bottom
from .menu_identity import restore_full_menu_header

MENU='com.meituan.msc.modules.container.MSCActivity'
DETAIL='com.meituan.msc.modules.container.MSCTransparentActivity'
PREVIEW='com.sankuai.waimai.bussiness.order.confirm.OrderConfirmActivity'


def element_xpath(root,node):
    parents={c:p for p in root.iter() for c in p};steps=[]
    while node in parents:
        parent=parents[node];same=[c for c in parent if c.tag==node.tag]
        steps.append(node.tag+'['+str(same.index(node)+1)+']');node=parent
    return '/'+node.tag+'/'+'/'.join(reversed(steps))


def empty_menu_baseline(xml,capture_id,store):
    if parse_retail_header(xml)['shop_name_raw']!=store:raise ValueError('empty_cart_wrong_store')
    return empty_menu_footer_baseline(xml,capture_id)


def empty_menu_footer_baseline(xml,capture_id):
    """Footer only; caller must separately prove the full store identity."""
    root=ET.fromstring(xml);raw=texts(root)
    if '预估券后' in raw or any(re.fullmatch(r'\(共\d+件商品\)',t) for t in raw):
        raise ValueError('cart_not_empty')
    nodes=[n for n in root.iter() if re.fullmatch(r'[¥￥]\d+(?:\.\d+)?起送',n.get('text',''))]
    if len(nodes)!=1:raise ValueError('empty_cart_minimum_not_unique')
    parents={c:p for p in root.iter() for c in p};row=nodes[0]
    def fee_text(t):
        return ('打包费' in t or '配送费' in t
                or re.fullmatch(r'配送[¥￥]\d+(?:\.\d+)?',t) is not None)
    # Known footer contains minimum-order action and fees, no quantity badge.
    while row in parents and not any(fee_text(t) for t in texts(row)):
        row=parents[row]
    footer=texts(row)
    if any(re.fullmatch(r'\d+',t) for t in footer) or any(t in footer for t in ['商品','选规格','加入购物车']):
        raise ValueError('empty_cart_footer_ambiguous')
    if not any(fee_text(t) for t in footer):raise ValueError('empty_cart_footer_unverified')
    return {'item_count':0,'verified_empty':True,'capture_id':capture_id,
            'review_basis':'observed_minimum_order_footer_no_quantity_badge','raw_footer':footer}


def cart_identity(cart,name,variant):
    raw=cart['raw_cart_texts']
    if not all(t in raw for t in [name,'规格: '+variant,'(共1件商品)','1']):
        raise ValueError('single_cart_item_identity_mismatch')


def minus_xpath(xml,name,variant):
    root=ET.fromstring(xml);parents={c:p for p in root.iter() for c in p};found=[]
    for node in root.iter():
        if node.get('text')!='1':continue
        group=node
        for _ in range(3):group=parents.get(group)
        if group is None or len(group)!=3 or texts(group[1])!=['1'] or texts(group[0]):continue
        ancestor=group
        while ancestor in parents and name not in texts(ancestor):ancestor=parents[ancestor]
        raw=texts(ancestor)
        if name not in raw or '规格: '+variant not in raw or '商品总价' in raw or '预估券后' in raw:continue
        found.append(group[0])
    if len(found)!=1:raise ValueError('owned_minus_control_ambiguous')
    return element_xpath(root,found[0])


class DetailItemUI:
    def __init__(self, directory, target, context, entry_evidence_id, *, allow_minimum_deferral=False):
        self.directory=Path(directory);self.target=target;self.context=context
        self.entry_evidence_id=entry_evidence_id;self.ledger=ItemLedger(directory)
        self.allow_minimum_deferral=allow_minimum_deferral
        self.last_xml=None;self.last_meta=None;self.evidence=[]

    def capture(self,stage):
        self.last_xml,self.last_meta=self.ui.snapshot(stage)
        self.evidence.append(self.ui.last_path.stem)
        return self.last_xml,self.last_meta

    def click(self,text,stage,activity):
        if self.last_meta['activity']!=activity:raise ValueError('item_activity_changed:'+stage)
        self.last_xml,self.last_meta=self.ui.mutate('xpath','//*[@text='+xpath_literal(text)+']',stage,activity)
        self.evidence.append(self.ui.last_path.stem)

    def back(self,stage,activity):
        self.capture(stage+'_before')
        if self.last_meta['activity']!=activity:raise ValueError('item_back_activity_changed')
        assert_device_allowed(self.device);self.driver.back();time.sleep(3)
        return self.capture(stage)

    def open_product_details(self,menu_title):
        xml,_=self.capture('item_details_menu_baseline')
        self.last_xml,self.last_meta=restore_full_menu_header(self.driver,self.ui,self.device,self.target['store'],self.last_xml,self.last_meta)
        self.evidence.append(self.ui.last_path.stem);xml=self.last_xml
        baseline=empty_menu_baseline(xml,self.ui.last_path.stem,self.target['store'])
        reveal_states=set()
        for attempt in range(5):
            root=ET.fromstring(self.last_xml)
            labels=[n for n in root.iter() if n.get('text')==menu_title]
            scope=product_menu_scope(self.last_xml)
            if len(labels)>1 or scope is None:raise ValueError('current_product_title_not_unique')
            # Header expansion may move a just-discovered lower title entirely
            # outside AX. Reveal only this known product in the observed pane.
            bounds=tuple(map(int,re.findall(r'\d+',labels[0].get('bounds','')))) if labels else ()
            pane=tuple(map(int,re.findall(r'\d+',scope.get('bounds',''))))
            bottom=menu_visible_bottom(self.last_xml)
            if (labels and len(bounds)!=4) or len(pane)!=4:raise ValueError('current_product_bounds_missing')
            if bounds and bounds[1]>=pane[1] and bounds[3]<=bottom-8:break
            reveal_state=(pane,bounds)
            if attempt==4 or reveal_state in reveal_states:raise ValueError('current_product_title_occluded_no_progress')
            reveal_states.add(reveal_state)
            selector='//*[@class="androidx.recyclerview.widget.RecyclerView"][@bounds='+xpath_literal(scope.get('bounds'))+']'
            controls=self.driver.find_elements('xpath',selector)
            if len(controls)!=1:raise ValueError('current_product_reveal_scope_not_unique')
            rect=controls[0].rect;height=min(rect['height'],bottom-rect['y'])
            if height<160:raise ValueError('current_product_reveal_body_occluded')
            self.capture('item_details_reveal_current_title_preflight');assert_device_allowed(self.device)
            self.driver.execute_script('mobile: scrollGesture',{'left':int(rect['x']+rect['width']*.1),
                'top':int(rect['y']+height*.05),'width':int(rect['width']*.8),'height':int(height*.85),
                'direction':'down' if not bounds or bounds[3]>bottom-8 else 'up','percent':.35})
            time.sleep(3);self.capture('item_details_reveal_current_title')
        self.click(menu_title,'item_details_open_product',MENU)
        if self.last_meta['activity']!=DETAIL:raise ValueError('product_detail_not_open')
        detail_id=self.ui.last_path.stem
        detail_texts=texts(ET.fromstring(self.last_xml))
        sales=[t for t in detail_texts if re.fullmatch(r'月售\d+\+?',t)]
        return baseline,detail_id,sales[0] if len(sales)==1 else None

    def open_variant(self,menu_title):
        baseline,detail_id,sales=self.open_product_details(menu_title)
        self.click('加入购物车','item_details_open_variant',DETAIL)
        if self.last_meta['activity']!=MENU:raise ValueError('variant_dialog_activity_unverified')
        dialog=parse_retail_variants(self.last_xml)
        canonical=dialog['product_name_raw']
        # AX image/quantity prefix 0 was observed; only accept an exact suffix
        # match with full actual dialog name, never remove branch/packaging data.
        if canonical!=menu_title and '0'+canonical!=menu_title:
            raise ValueError('dialog_product_full_title_mismatch')
        if not dialog['all_options_visible']:raise ValueError('variant_options_not_fully_visible')
        return baseline,dialog,detail_id,sales

    def restore(self):
        state=self.ledger.read()
        if not state or state['status'] not in {'in_cart','quoted_needs_restore'}:
            raise ValueError('owned_cart_not_ready_for_restore')
        xml,meta=self.capture('item_details_restore_preflight')
        cart=parse_cart_breakdown(xml,self.ui.last_path.stem);identity=state['identity']
        cart_identity(cart,identity['name'],identity['variant'])
        if state.get('quote') and any(v is not None and money(v)!=money(state['quote'][k]) for k,v in cart['amounts'].items()):
            raise ValueError('cart_changed_before_restore')
        selector=minus_xpath(xml,identity['name'],identity['variant'])
        self.ledger.prepare_restore(identity,1,self.ui.last_path.stem,device_allowed=True)
        self.last_xml,self.last_meta=self.ui.mutate('xpath',selector,'item_details_remove_owned_unit',meta['activity'])
        self.evidence.append(self.ui.last_path.stem)
        if self.last_meta['activity']!=DETAIL:raise ValueError('restore_did_not_return_to_product')
        self.back('item_details_return_empty_menu',DETAIL)
        self.last_xml,self.last_meta=restore_full_menu_header(self.driver,self.ui,self.device,self.target['store'],self.last_xml,self.last_meta)
        self.evidence.append(self.ui.last_path.stem)
        baseline=empty_menu_baseline(self.last_xml,self.ui.last_path.stem,self.target['store'])
        self.ledger.restored(baseline)

    def restore_owned_current(self):
        """Recover a held, identified one-unit cart without a second addition."""
        self.device=os.environ['ANDROID_UDID']
        with device_lock(self.device):
            assert_device_allowed(self.device)
            state=self.ledger.read()
            if not state or state['status'] not in {'in_cart','quoted_needs_restore'}:
                raise ValueError('owned_cart_recovery_state_mismatch')
            self.driver=connect_device(os.getenv('APPIUM_URL','http://127.0.0.1:4723'),options=UiAutomator2Options().load_capabilities({
                'platformName':'Android','appium:automationName':'UiAutomator2','appium:udid':self.device,
                'appium:noReset':True,'appium:autoLaunch':False,'appium:newCommandTimeout':90}))
            try:
                self.driver.update_settings({'waitForIdleTimeout':2000,'disableIdLocatorAutocompletion':True})
                self.ui=FoodNativeAddressUI(self.driver,self.device,'12.68.402',capture_channel='flash',max_actions=20)
                self.restore()
                return self.ledger.read()['status']
            finally:self.driver.quit()

    def execute(self,menu_title,options=None):
        """options=None inspects variants only; explicit options performs one SKU."""
        self.device=os.environ['ANDROID_UDID']
        with device_lock(self.device):
            assert_device_allowed(self.device)
            pending=self.ledger.read()
            safe_retry=(pending and pending['status']=='incomplete_restored'
                        and pending.get('owned_quantity')==0 and pending.get('restore_verified'))
            if pending and pending['status'] not in {'complete','deferred_below_minimum'} and not safe_retry:
                raise ValueError('unfinished_item_requires_recovery_before_navigation')
            if safe_retry:
                old=pending['identity']
                if menu_title not in {old['name'],'0'+old['name']} or (options is not None and options.get('温度')!=old['variant']):
                    raise ValueError('retry_cannot_navigate_to_another_item')
            contexts=rows('SELECT observed_at,device_id,city_code,location_label FROM flash_city_contexts WHERE id=?',
                          (self.context['city_context_id'],))
            if len(contexts)!=1 or contexts[0]['device_id']!=self.device or contexts[0]['city_code']!=self.target['city_code']:
                raise ValueError('item_city_context_mismatch')
            if contexts[0]['location_label']!=self.context['location_label']:
                raise ValueError('item_location_context_mismatch')
            if not 0<=(datetime.now(timezone.utc)-datetime.fromisoformat(contexts[0]['observed_at'])).total_seconds()<900:
                raise ValueError('fresh_context_refresh_required')
            self.driver=connect_device(os.getenv('APPIUM_URL','http://127.0.0.1:4723'),options=UiAutomator2Options().load_capabilities({
                'platformName':'Android','appium:automationName':'UiAutomator2','appium:udid':self.device,
                'appium:noReset':True,'appium:autoLaunch':False,'appium:newCommandTimeout':90}))
            self.driver.update_settings({'waitForIdleTimeout':2000,'disableIdLocatorAutocompletion':True})
            self.ui=FoodNativeAddressUI(self.driver,self.device,'12.68.402',capture_channel='flash',max_actions=50)
            try:
                baseline,dialog,detail_id,sales=self.open_variant(menu_title)
                groups=dialog['groups']
                if options is None:
                    result={'status':'variants_enumerated','dialog':dialog,'evidence_id':self.ui.last_path.stem}
                    self.back('item_details_close_inspection_dialog',MENU)
                    if self.last_meta['activity']==DETAIL:self.back('item_details_close_inspection_product',DETAIL)
                    self.last_xml,self.last_meta=restore_full_menu_header(self.driver,self.ui,self.device,self.target['store'],self.last_xml,self.last_meta)
                    self.evidence.append(self.ui.last_path.stem)
                    empty_menu_baseline(self.last_xml,self.ui.last_path.stem,self.target['store'])
                    return result
                if set(options)!=set(g['name'] for g in groups):raise ValueError('variant_dimensions_mismatch')
                for group in groups:
                    value=options[group['name']]
                    if value not in group['options']:raise ValueError('variant_option_not_observed')
                    states=option_visual_states(self.last_xml,self.ui.last_path.with_suffix('.png'),groups)
                    selected=states[group['name']][value]['selected']
                    if selected is None:raise ValueError('option_selection_visual_ambiguous')
                    if not selected:self.click(value,'item_details_select_'+group['name'],MENU)
                    states=option_visual_states(self.last_xml,self.ui.last_path.with_suffix('.png'),groups)
                    choices=states[group['name']]
                    if choices[value]['selected'] is not True or any(v['selected'] is not False for k,v in choices.items() if k!=value):
                        raise ValueError('selected_option_readback_failed')
                # This adapter currently supports a temperature dimension and a
                # fixed one-option package dimension. Multiple package sizes
                # need their own cart-spec binding, and must hold instead.
                if any(g['name']!='温度' and len(g['options'])>1 for g in groups):
                    raise ValueError('multi_package_cart_binding_needs_calibration')
                variant=options.get('温度')
                if not variant:raise ValueError('cart_variant_binding_needs_calibration')
                identity={'store':self.target['store'],'name':dialog['product_name_raw'],'variant':variant}
                variant_id=self.ui.last_path.stem
                if safe_retry:self.ledger.retry_same_item(identity,baseline)
                else:self.ledger.begin(identity,baseline)
                self.ledger.prepare_add()
                self.click('加入购物车','item_details_add_owned_one',MENU)
                if self.last_meta['activity']!=DETAIL:raise ValueError('add_readback_requires_detail')
                self.click('购物车','item_details_cart_readback',DETAIL)
                cart=parse_cart_breakdown(self.last_xml,self.ui.last_path.stem)
                cart_identity(cart,identity['name'],variant)
                self.ledger.confirm_added(identity,1,self.ui.last_path.stem)
                initial_amounts=cart['amounts'].copy()
                for label in ['商品优惠','满减活动','优惠券','红包']:
                    raw=texts(ET.fromstring(self.last_xml))
                    if raw.count(label)==1:self.click(label,'item_details_expand_'+label,DETAIL)
                cart=parse_cart_breakdown(self.last_xml,self.ui.last_path.stem)
                if any(v is not None and cart['amounts'].get(k) is not None and money(v)!=money(cart['amounts'][k])
                       for k,v in initial_amounts.items()):
                    raise ValueError('discount_scenario_changed_during_expansion')
                before=self.ui.last_path
                cart_identity(cart,identity['name'],variant)
                if cart['missing']==['coupon'] and cart.get('checkout_available'):
                    self.click('去结算','item_details_preview_only',DETAIL)
                    preview=self.ui.last_path
                    self.back('item_details_return_from_preview',PREVIEW)
                    cart=verify_unavailable_coupon(before,preview,self.ui.last_path,**identity)
                if cart['missing']:
                    state=self.ledger.read();state['missing_fields']=cart['missing'];state['cart_readback']=cart
                    self.ledger.save(state)
                    self.restore()
                    if self.allow_minimum_deferral and cart.get('minimum_order_gap') and not cart.get('checkout_available'):
                        record={**identity,**cart['amounts'],'amount_evidence':cart['amount_evidence'],
                            'province':self.target['province'],'city':self.target['city'],
                            'sampling_location':self.context['location_label'],'target_id':self.target['target_id'],
                            'quantity':1,'sales':sales,'variant_options':options,'missing_fields':cart['missing'],
                            'minimum_order_gap':cart['minimum_order_gap'],'source':'live_ui',
                            'price_basis':'cart_goods_before_unverified_discounts','native_location_context':self.context,
                            'source_target':self.target,'cart_evidence_id':before.stem,
                            'conditions_raw':cart['raw_cart_texts'],'variant_evidence_id':variant_id,
                            'detail_evidence_id':detail_id,'capture_provenance':{
                                id:read_capture(ROOT/'data/captures'/(id+'.xml'))[1]
                                for id in {before.stem,variant_id,detail_id,self.entry_evidence_id}}}
                        self.ledger.defer_below_minimum(record)
                        return {'status':'deferred_below_minimum','identity':identity,'options':options,'record':record}
                    raise ValueError('amounts_missing_hold_same_item:'+','.join(cart['missing']))
                quote={**identity,**cart['amounts'],'amount_evidence':cart['amount_evidence'],
                    'province':self.target['province'],'city':self.target['city'],'sampling_location':self.context['location_label'],
                    'target_id':self.target['target_id'],'source':'live_ui','quantity':1,'sales':sales,
                    'price_basis':'estimated_goods_after_four_discounts','identity_verified':True,'scenario_stable':True,
                    'scenario_fingerprint':hashlib.sha256(json.dumps(cart['raw_cart_texts'],ensure_ascii=False).encode()).hexdigest(),
                    'variant_options':options,'variant_evidence_id':variant_id,'detail_evidence_id':detail_id,
                    'store_entry_evidence_id':self.entry_evidence_id,'native_location_context':self.context,
                    'source_target':self.target,'conditions_raw':cart['raw_cart_texts'],
                    'qualification_notes':cart.get('qualification_notes',[]),'delivery_verified':False}
                quote['capture_provenance']={id:read_capture(ROOT/'data/captures'/(id+'.xml'))[1]
                    for id in set(self.evidence+[self.entry_evidence_id])}
                self.ledger.quote(quote);self.restore()
                return {'status':self.ledger.read()['status'],'identity':identity,'options':options,'quote':quote}
            except Exception:
                # Keep intent, ownership and all evidence on any error. Never
                # perform blind cleanup, re-add, or next-item navigation here.
                state=self.ledger.read()
                if state and state['status'] not in {'complete','deferred_below_minimum'}:
                    state['last_action_capture']=self.ui.last_path.stem if self.ui.last_path else None
                    state['attempt_evidence_ids']=self.evidence;self.ledger.save(state)
                raise
            finally:self.driver.quit()
