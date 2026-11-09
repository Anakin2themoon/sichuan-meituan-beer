"""Finite real food-home directory paging, never a full-platform coverage claim."""
import os
import re
import time
import xml.etree.ElementTree as ET
from .device_gate import assert_device_allowed
from .device_lock import device_lock
from .diagnostics import command
from .food_live import profile,register_food_directory,parse_food_shop_cards
from .live_address import FoodNativeAddressUI
from .location_navigation import NavigationStop
from .native_poi import visible_nodes
from .store import rows


class ObservedFoodShopDiscoverer:
    def __init__(self,ui,confirmation_id,limit=3):
        if not 1<=limit<=10:raise ValueError("directory_page_limit_requires_1_to_10")
        self.ui,self.confirmation_id,self.limit=ui,confirmation_id,limit
        records=rows("""SELECT lc.*,e.device_id,l.label FROM location_channel_confirmations lc
                        JOIN evidence e ON e.id=lc.evidence_id JOIN locations l ON l.id=lc.location_id
                        WHERE lc.id=? AND lc.channel='food'""",(confirmation_id,))
        if not records or records[0]['device_id']!=ui.udid:
            raise ValueError('food_confirmation_for_this_device_required')
        self.confirmation=records[0]

    def discover(self):
        shop_ids=set();seen=set();evidence=[];can_more=True;reason='page_limit'
        for index in range(self.limit):
            assert_device_allowed(self.ui.udid)
            xml,m=self.ui.snapshot('food_directory_scroll_page');root=ET.fromstring(xml)
            if m['activity']!=self.ui.cfg['home_activity']:
                raise NavigationStop('needs_review','food_home_directory_not_visible')
            headers=[n for n in visible_nodes(root) if n.get('resource-id')==self.ui.cfg['address_id']]
            if index==0 and len(headers)!=1:
                raise NavigationStop('needs_review','initial_directory_address_missing')
            if headers and (len(headers)!=1 or (headers[0].get('text') or headers[0].get('content-desc') or '').removesuffix(self.ui.cfg['address_suffix'])!=self.confirmation['label']):
                raise NavigationStop('needs_review','directory_current_address_mismatch')
            report=register_food_directory(self.ui.last_path,self.confirmation_id)
            shop_ids.update(report['shop_ids']);evidence.append(self.ui.last_path.stem)
            signature=tuple((c['name'],c['sales_raw']) for c in parse_food_shop_cards(xml,self.ui.cfg))
            if not can_more:
                reason='observed_container_end_only';break
            if signature in seen:
                reason='repeated_visible_cards';break
            seen.add(signature)
            if index==self.limit-1:break
            # IDs and activity originate in the reviewed actual homepage XML.
            containers=[n for n in visible_nodes(root) if n.get('resource-id')==self.ui.cfg['directory_scroll_id']]
            if len(containers)!=1 or not any(n.get('resource-id')==self.ui.cfg['directory_card_list_id'] for n in visible_nodes(containers[0])):
                raise NavigationStop('needs_review','directory_container_does_not_contain_shop_list')
            elements=self.ui.driver.find_elements('id',self.ui.cfg['directory_scroll_id'])
            if len(elements)!=1 or str(elements[0].get_attribute('scrollable')).lower()!='true':
                raise NavigationStop('needs_review','food_directory_scroll_container_unverified')
            assert_device_allowed(self.ui.udid)
            # Re-read security state immediately before the gesture.
            self.ui.snapshot('food_directory_scroll_before')
            if self.ui.action_guard:self.ui.action_guard()
            time.sleep(4)
            can_more=bool(self.ui.driver.execute_script('mobile: scrollGesture',
                           {'elementId':elements[0].id,'direction':'down','percent':0.7}))
            time.sleep(4)
        return {'status':'partial_unverified_end','reason':reason,'shop_ids':sorted(shop_ids),
                'distinct_local_shop_records':len(shop_ids),'pages':len(evidence),'evidence':evidence,
                'full_directory_verified':False,'menu_tasks_queued':False}


def run_food_discovery(confirmation_id,limit=3,*,action_guard=None):
    from appium import webdriver
    from appium.options.android import UiAutomator2Options
    udid=os.environ['ANDROID_UDID'];cfg=profile()
    with device_lock(udid):
        assert_device_allowed(udid)
        version=command(['adb','-s',udid,'shell','dumpsys','package',cfg['package_name']])['output']
        match=re.search(r'versionName=(\S+)',version)
        if not match or match.group(1)!=cfg['app_version']:raise ValueError('unobserved_app_version')
        opts=UiAutomator2Options().load_capabilities({'platformName':'Android','appium:automationName':'UiAutomator2',
              'appium:udid':udid,'appium:noReset':True,'appium:newCommandTimeout':90})
        driver=webdriver.Remote(os.getenv('APPIUM_URL','http://127.0.0.1:4723'),options=opts)
        try:
            driver.update_settings({'waitForIdleTimeout':2000,'disableIdLocatorAutocompletion':True})
            ui=FoodNativeAddressUI(driver,udid,match.group(1),action_guard=action_guard)
            try:return ObservedFoodShopDiscoverer(ui,confirmation_id,limit).discover()
            except NavigationStop as stopped:
                return {'status':stopped.status,'reason':stopped.reason,'last_evidence_id':ui.last_path.stem if ui.last_path else None,
                        'full_directory_verified':False,'auto_retry':False}
        finally:driver.quit()
