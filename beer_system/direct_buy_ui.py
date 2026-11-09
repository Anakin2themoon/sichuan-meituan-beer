"""Only default SKU -> immediate buy -> preview; no explicit cart addition."""
from .device_session import connect_device
import json
import os
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime,timezone
from pathlib import Path
from appium import webdriver
from appium.options.android import UiAutomator2Options
from .detail_item_ui import DetailItemUI,MENU,DETAIL,PREVIEW,empty_menu_baseline
from .detail_region import atomic_json
from .direct_buy_checks import DirectBuyChecks
from .device_gate import assert_device_allowed
from .collection_control import assert_collection_enabled
from .device_lock import device_lock
from .live_address import FoodNativeAddressUI
from .retail_observations import parse_retail_variants,profile
from .variant_selection import option_visual_states
from .order_preview import merge_preview_frames,compact,preview_content_region,preview_text_in_body,parse_order_preview
from .cart_breakdown import texts
from .menu_identity import restore_full_menu_header
from .store import rows,now


class DirectBuyUI(DetailItemUI):
    def __init__(self,directory,target,context,entry_evidence_id,journal_directory):
        super().__init__(directory,target,context,entry_evidence_id)
        self.journal=DirectBuyChecks(journal_directory)
        self.intent_path=Path(journal_directory)/'ui_intent.json'

    def intent(self,step,name):
        atomic_json(self.intent_path,{'status':step,'target_id':self.target['target_id'],'store':self.target['store'],
            'name':name,'observed_at':now(),'cart_add_clicked':False,'order_submitted':False,'payment_clicked':False,
            'last_capture_id':self.ui.last_path.stem if self.ui.last_path else None})

    def require_context(self):
        contexts=rows('SELECT device_id,city_code,location_label,observed_at FROM flash_city_contexts WHERE id=?',
                      (self.context['city_context_id'],))
        if (len(contexts)!=1 or contexts[0]['device_id']!=self.device or contexts[0]['city_code']!=self.target['city_code']
            or contexts[0]['location_label']!=self.context['location_label']):raise ValueError('direct_buy_city_context_mismatch')
        if not 0<=(datetime.now(timezone.utc)-datetime.fromisoformat(contexts[0]['observed_at'])).total_seconds()<900:
            raise ValueError('fresh_context_refresh_required')

    def recover_interrupted_product_open(self):
        """Only a proven same-store empty menu can clear opening_product."""
        self.device=os.environ['ANDROID_UDID']
        with device_lock(self.device):
            assert_device_allowed(self.device)
            intent=json.loads(self.intent_path.read_text(encoding='utf-8'))
            if (intent.get('status')!='opening_product' or intent.get('target_id')!=self.target['target_id']
                or any(intent.get(k) for k in ['cart_add_clicked','order_submitted','payment_clicked'])):
                raise ValueError('direct_buy_interrupted_ui_requires_recovery')
            self.driver=connect_device(os.getenv('APPIUM_URL','http://127.0.0.1:4723'),options=UiAutomator2Options().load_capabilities({
                'platformName':'Android','appium:automationName':'UiAutomator2','appium:udid':self.device,
                'appium:noReset':True,'appium:autoLaunch':False,'appium:newCommandTimeout':90}))
            self.ui=FoodNativeAddressUI(self.driver,self.device,'12.68.402',capture_channel='flash',max_actions=10)
            self.driver.update_settings({'waitForIdleTimeout':2000,'disableIdLocatorAutocompletion':True})
            try:
                self.capture('direct_default_open_recovery_readback')
                if self.last_meta['activity']!=MENU:raise ValueError('direct_buy_recovery_requires_empty_menu')
                self.last_xml,self.last_meta=restore_full_menu_header(self.driver,self.ui,self.device,self.target['store'],self.last_xml,self.last_meta)
                baseline=empty_menu_baseline(self.last_xml,self.ui.last_path.stem,self.target['store'])
                folder=self.intent_path.parent/'recovered_intents';folder.mkdir(exist_ok=True)
                atomic_json(folder/(baseline['capture_id']+'.json'),{'interrupted_intent':intent,'recovery_baseline':baseline})
                intent.update(status='idle',recovery_evidence_id=baseline['capture_id'],
                              recovery_reason='same_store_empty_menu_verified_after_interrupted_product_open')
                atomic_json(self.intent_path,intent)
            finally:self.driver.quit()

    def scroll_preview_body(self,name,*,percent=.12,direction='down'):
        assert_collection_enabled()
        self.capture('direct_default_breakdown_scroll_preflight');assert_device_allowed(self.device)
        if self.last_meta['activity']!=PREVIEW:raise ValueError('preview_body_scroll_wrong_activity')
        left,top,right,bottom=preview_content_region(self.last_xml)
        self.driver.execute_script('mobile: scrollGesture',{'left':int(left+(right-left)*.1),
            'top':int(top+(bottom-top)*.05),'width':int((right-left)*.8),'height':int((bottom-top)*.85),
            'direction':direction,'percent':percent})
        time.sleep(3);self.capture('direct_default_breakdown_scrolled')
        if self.last_meta['activity']!=PREVIEW:raise ValueError('breakdown_scroll_left_preview')
        parse_order_preview(self.last_xml,self.ui.last_path.stem,store=self.target['store'],name=name)

    def reveal_preview_text(self,name,label):
        for attempt in range(4):
            if preview_text_in_body(self.last_xml,label):return
            if attempt==3:raise ValueError('preview_action_occluded:'+label)
            nodes=[n for n in ET.fromstring(self.last_xml).iter() if n.get('text')==label]
            if len(nodes)>1:raise ValueError('preview_action_not_unique:'+label)
            area=preview_content_region(self.last_xml);height=(area[3]-area[1])*.85
            b=tuple(map(int,re.findall(r'-?\d+',nodes[0].get('bounds','')))) if nodes else ()
            direction='up' if b and b[1]<area[1]+8 else 'down'
            distance=(max(0,b[3]-area[3])+45) if b and direction=='down' else height*.12
            self.scroll_preview_body(name,percent=max(.05,min(.25,distance/height)),direction=direction)

    def read_preview(self,name,check):
        raw=texts(ET.fromstring(self.last_xml))
        if raw.count('一键使用')==1 and ('有可用券' in raw or '使用最佳优惠组合，可再减' in raw):
            # Apply an already available combination in preview only. No claim,
            # membership, address selection, submission or payment is allowed.
            check['before_combination_evidence_id']=self.ui.last_path.stem
            self.intent('applying_existing_preview_combination',name)
            self.reveal_preview_text(name,'一键使用')
            check['combination_action_evidence_id']=self.ui.last_path.stem
            self.click('一键使用','direct_default_existing_combination',PREVIEW)
            if self.last_meta['activity']!=PREVIEW:raise ValueError('existing_combination_left_preview')
            check['existing_combination_applied']=True
        frames=[self.ui.last_path]
        if texts(ET.fromstring(self.last_xml)).count('活动')==1:
            self.reveal_preview_text(name,'活动');frames.append(self.ui.last_path)
            raw=texts(ET.fromstring(self.last_xml))
            if not any(t in raw for t in ['折扣商品','门店新客立减','配送费立减']):
                self.click('活动','direct_default_activity_breakdown',PREVIEW)
            frames.append(self.ui.last_path)
        frames=list(dict.fromkeys(frames))
        quote=merge_preview_frames(frames,store=self.target['store'],name=name)
        # Scroll only the evidenced confirmation content RecyclerView. Small
        # steps keep full store and item identity visible in every merged frame.
        for _ in range(2):
            if not quote['missing'] and 'shipping_discount' in quote['extra']:break
            self.scroll_preview_body(name,percent=.10)
            frames.append(self.ui.last_path)
            quote=merge_preview_frames(frames,store=self.target['store'],name=name)
        return quote

    def inspect_twice(self,menu_title):
        assert_collection_enabled()
        self.device=os.environ['ANDROID_UDID'];last=None
        with device_lock(self.device):
            assert_device_allowed(self.device)
            self.driver=connect_device(os.getenv('APPIUM_URL','http://127.0.0.1:4723'),options=UiAutomator2Options().load_capabilities({
                'platformName':'Android','appium:automationName':'UiAutomator2','appium:udid':self.device,
                'appium:noReset':True,'appium:autoLaunch':False,'appium:newCommandTimeout':90}))
            self.ui=FoodNativeAddressUI(self.driver,self.device,'12.68.402',capture_channel='flash',max_actions=80)
            self.driver.update_settings({'waitForIdleTimeout':2000,'disableIdLocatorAutocompletion':True})
            try:
                for attempt in range(3):
                    self.require_context()
                    self.capture('direct_default_start');self.intent('opening_product',menu_title)
                    _,detail_id,sales=self.open_product_details(menu_title)
                    raw=texts(ET.fromstring(self.last_xml))
                    name=menu_title[1:] if menu_title.startswith('0') else menu_title
                    identity={'target_id':self.target['target_id'],'province':self.target['province'],'city':self.target['city'],
                              'sampling_location':self.context['location_label'],'store':self.target['store'],'name':name,'sales':sales}
                    check={'entry_evidence_id':detail_id,'default_options':None,'source_context':self.context,
                           'fresh_native_context_verified':True,
                           'cart_add_clicked':False,'order_submitted':False,'payment_clicked':False}
                    if '立即购买' not in raw:
                        check['reason']='default_immediate_buy_not_available:'+('凑单购买' if '凑单购买' in raw else 'unknown_entry')
                        self.back('direct_default_unavailable_return',DETAIL)
                    else:
                        self.intent('opening_default_dialog',name)
                        self.click('立即购买','direct_default_open_default_dialog',DETAIL)
                        had_dialog=self.last_meta['activity']==MENU
                        if had_dialog:
                            cfg=profile();cfg['cart_label']='立即购买'
                            dialog=parse_retail_variants(self.last_xml,cfg,require_quantity=False)
                            canonical=dialog['product_name_raw']
                            if compact(menu_title) not in {compact(canonical),compact('0'+canonical)} or not dialog['all_options_visible']:
                                raise ValueError('direct_default_product_or_options_unverified')
                            name=canonical;identity['name']=canonical
                            states=option_visual_states(self.last_xml,self.ui.last_path.with_suffix('.png'),dialog['groups'])
                            selected={}
                            for group,options in states.items():
                                choices=[v for v,state in options.items() if state['selected'] is True]
                                if len(choices)!=1:raise ValueError('default_option_not_uniquely_selected')
                                selected[group]=choices[0]
                            check['default_options']=selected;check['default_dialog_evidence_id']=self.ui.last_path.stem
                            self.intent('opening_order_preview',name)
                            self.click('立即购买','direct_default_order_preview',MENU)
                        elif self.last_meta['activity']==PREVIEW:
                            # Single-SKU items can open confirmation directly.
                            # The quote parser still requires exact item + qty 1.
                            check['default_options']={}
                        if self.last_meta['activity']!=PREVIEW:raise ValueError('direct_default_order_preview_not_open')
                        check['quote']=self.read_preview(name,check)
                        self.intent('returning_from_preview',name)
                        self.back('direct_default_exit_preview',PREVIEW)
                        if had_dialog:
                            if self.last_meta['activity']!=MENU:raise ValueError('direct_default_return_dialog_unverified')
                            self.back('direct_default_exit_dialog',MENU)
                        if self.last_meta['activity']!=DETAIL:raise ValueError('direct_default_return_detail_unverified')
                        self.back('direct_default_return_store',DETAIL)
                    self.last_xml,self.last_meta=restore_full_menu_header(self.driver,self.ui,self.device,self.target['store'],self.last_xml,self.last_meta)
                    baseline=empty_menu_baseline(self.last_xml,self.ui.last_path.stem,self.target['store'])
                    check.update(return_baseline_verified=True,return_evidence_id=baseline['capture_id'])
                    last=self.journal.record(identity,check);self.intent('idle',name)
                    if last['status']=='verified_twice':return last
                    # A truly missing direct-buy entry is checked independently
                    # twice, then stays queued for the next round, never success.
                    if attempt>=1 and 'reason' in check:return last
                return last
            finally:self.driver.quit()
