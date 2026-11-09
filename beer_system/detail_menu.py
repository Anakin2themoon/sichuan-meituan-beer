"""One native menu navigation step, with explicit category and end readback."""
from .device_session import connect_device
import os
import re
import time
from appium import webdriver
from appium.options.android import UiAutomator2Options
from .device_gate import assert_device_allowed
from .device_lock import device_lock
from .live_address import FoodNativeAddressUI,xpath_literal
from .detail_item_ui import MENU,empty_menu_baseline,empty_menu_footer_baseline
from .flash_store_menu import (sidebar_scope,navigable_sidebar_categories,product_menu_scope,
                               menu_visible_bottom,parse_store_cards)
from .cart_breakdown import texts
from .menu_identity import restore_full_menu_header,menu_continuity_identity,remember_menu_continuity
from .menu_identity import menu_screen_fingerprint
import xml.etree.ElementTree as ET


def menu_signature(xml):
    return [c['product_name_raw'] for c in parse_store_cards(xml)]


def menu_viewport_anchors(xml):
    result={}
    for kind,scope in [('products',product_menu_scope(xml)),('categories',sidebar_scope(xml))]:
        result[kind]=menu_screen_fingerprint(ET.tostring(scope,encoding='unicode')) if scope is not None else None
    return result


def category_heading_visible(xml,label):
    pane=product_menu_scope(xml)
    if pane is None:return False
    for row in pane:
        values=texts(row)
        if (values and values[0]==label and len(values)<=2
            and not any(t.startswith(('¥','￥','月售')) for t in values)):
            return True
    return False


def navigate_menu(store,*,category=None,scroll=None):
    if scroll not in {None,'products','categories'}:raise ValueError('invalid_menu_scroll')
    if category is not None and scroll is not None:raise ValueError('one_menu_action_required')
    device=os.environ['ANDROID_UDID']
    with device_lock(device):
        assert_device_allowed(device)
        driver=connect_device(os.getenv('APPIUM_URL','http://127.0.0.1:4723'),options=UiAutomator2Options().load_capabilities({
            'platformName':'Android','appium:automationName':'UiAutomator2','appium:udid':device,
            'appium:noReset':True,'appium:autoLaunch':False,'appium:newCommandTimeout':90}))
        try:
            driver.update_settings({'waitForIdleTimeout':2000,'disableIdLocatorAutocompletion':True})
            ui=FoodNativeAddressUI(driver,device,'12.68.402',capture_channel='flash')
            xml,meta=ui.snapshot('region_details_menu_preflight')
            if meta['activity']!=MENU:raise ValueError('detail_menu_activity_mismatch')
            initial_signature=menu_signature(xml)
            initial_pane=product_menu_scope(xml)
            initial_bounds=initial_pane.get('bounds') if initial_pane is not None else None
            proof_path=menu_continuity_identity(driver,device,store,ui.last_path) if category is None else None
            continuity_verified=proof_path is not None
            if continuity_verified:
                empty_menu_footer_baseline(xml,ui.last_path.stem)
            else:
                xml,meta=restore_full_menu_header(driver,ui,device,store,xml,meta)
                empty_menu_baseline(xml,ui.last_path.stem,store);proof_path=ui.last_path
            identity_evidence_id=proof_path.stem
            pane=product_menu_scope(xml)
            # Reading the full header expands the outer layout and can hide
            # the just-exposed last row. Restore that observed viewport before
            # returning/advancing, with exact product signature readback.
            if category is None and not continuity_verified and initial_bounds and pane is not None and pane.get('bounds')!=initial_bounds:
                rects=list(map(int,re.findall(r'\d+',pane.get('bounds',''))))
                if len(rects)!=4:raise ValueError('header_viewport_restore_bounds_missing')
                x,y,right,bottom=rects;bottom=min(bottom,menu_visible_bottom(xml));height=bottom-y
                if height<160:raise ValueError('header_viewport_restore_body_occluded')
                assert_device_allowed(device)
                driver.execute_script('mobile: scrollGesture',{'left':int(x+(right-x)*.1),'top':int(y+height*.05),
                    'width':int((right-x)*.8),'height':int(height*.85),'direction':'down','percent':.65})
                time.sleep(3);xml,meta=ui.snapshot('region_details_restore_observed_viewport')
                if meta['activity']!=MENU or menu_signature(xml)!=initial_signature:
                    raise ValueError('header_viewport_restore_signature_mismatch')
            before_id=ui.last_path.stem;before_signature=menu_signature(xml);can_more=None
            before_anchors=menu_viewport_anchors(xml)
            if category is not None:
                def select(label,stage):
                    nonlocal xml,meta
                    for reveal in range(9):
                        scope=sidebar_scope(xml)
                        if scope is None:raise ValueError('category_sidebar_missing')
                        if label in navigable_sidebar_categories(xml):break
                        if reveal==8:raise ValueError('category_not_visible_after_bounded_reveal')
                        b=list(map(int,re.findall(r'\d+',scope.get('bounds',''))))
                        if len(b)!=4:raise ValueError('category_sidebar_bounds_missing')
                        x,y,right,bottom=b;bottom=min(bottom,menu_visible_bottom(xml));height=bottom-y
                        if height<160:raise ValueError('category_sidebar_occluded')
                        assert_device_allowed(device)
                        driver.execute_script('mobile: scrollGesture',{'left':int(x+(right-x)*.15),
                            'top':int(y+height*.05),'width':int((right-x)*.7),'height':int(height*.85),
                            'direction':'down','percent':.45})
                        time.sleep(3);xml,meta=ui.snapshot('region_details_reveal_target_category')
                        if meta['activity']!=MENU:raise ValueError('category_reveal_changed_activity')
                    selector='//*[@class="android.widget.ScrollView"][@bounds='+xpath_literal(scope.get('bounds'))+']//*[@text='+xpath_literal(label)+']'
                    xml,meta=ui.mutate('xpath',selector,stage,MENU)
                    if meta['activity']!=MENU:raise ValueError('category_changed_activity')
                def heading(label):
                    return category_heading_visible(xml,label)
                select(category,'region_details_select_category')
                # Positive right-pane heading readback, rather than trusting a
                # click or a sidebar whose selected flag is absent from AX.
                if not heading(category):
                    others=[c for c in navigable_sidebar_categories(xml) if c!=category]
                    if not others:raise ValueError('category_heading_readback_not_verified')
                    select(others[0],'region_details_category_switch_away')
                    if not heading(others[0]):raise ValueError('alternate_category_heading_unverified')
                    select(category,'region_details_category_return_to_start')
                    if not heading(category):raise ValueError('category_heading_readback_not_verified')
            if scroll:
                scope=product_menu_scope(xml) if scroll=='products' else sidebar_scope(xml)
                if scope is None:raise ValueError('menu_scroll_scope_not_unique')
                selector='//*[@class='+xpath_literal(scope.get('class',scope.tag))+'][@bounds='+xpath_literal(scope.get('bounds'))+']'
                matches=driver.find_elements('xpath',selector)
                if len(matches)!=1:raise ValueError('menu_scroll_locator_not_unique')
                rect=matches[0].rect;bottom=min(rect['y']+rect['height'],menu_visible_bottom(xml))
                height=bottom-rect['y']
                if height<160:raise ValueError('menu_scroll_body_occluded')
                assert_device_allowed(device)
                can_more=driver.execute_script('mobile: scrollGesture',{
                    'left':int(rect['x']+rect['width']*.1),'top':int(rect['y']+height*.05),
                    'width':int(rect['width']*.8),'height':int(height*.85),'direction':'down','percent':.65})
                time.sleep(3);xml,meta=ui.snapshot('region_details_scroll_'+scroll)
                if meta['activity']!=MENU:raise ValueError('menu_changed_activity')
                if not isinstance(can_more,bool):raise ValueError('scroll_end_not_reported')
            remember_menu_continuity(driver,device,store,proof_path,ui.last_path)
            return {'evidence_id':ui.last_path.stem,'before_evidence_id':before_id,
                    'full_store_identity_evidence_id':identity_evidence_id,
                    'identity_basis':'same_session_exact_screen_continuity' if continuity_verified else 'full_header_readback',
                    'before_viewport_anchors':before_anchors,'viewport_anchors':menu_viewport_anchors(xml),
                    'cards':parse_store_cards(xml),'categories':navigable_sidebar_categories(xml),
                    'signature':menu_signature(xml),'before_signature':before_signature,
                    'can_scroll_more':can_more,'category_heading_verified':category is not None}
        finally:driver.quit()
