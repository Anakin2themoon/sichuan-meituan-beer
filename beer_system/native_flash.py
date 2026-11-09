"""Normal exported service entry and native-food / Flash address evidence.

Service URIs open UI only. They supply no city, coordinates, token or receipt.
"""
from .device_session import connect_device
import json
import os
import re
import time
from pathlib import Path
import xml.etree.ElementTree as ET
from .device_lock import device_lock
from .device_gate import assert_device_allowed
from .diagnostics import command
from .evidence import read_capture,register_capture
from .flash_alcohol import profile,field,checked
from .food_live import profile as food_profile,confirm_food_location
from .store import rows,connect,digest
from datetime import datetime


class FlashAddressReadbackPending(ValueError):
    def __init__(self,capture_path):
        super().__init__('flash_picker_full_search_address_readback_required')
        self.capture_path=Path(capture_path)
from .settings import ROOT


def expired_food_marketing_page(xml, metadata):
    """Only the observed ended campaign, never a refusal or verification page."""
    from .probe import block_reason
    from .native_poi import visible_nodes
    observed=json.loads((ROOT/'config/selectors/meituan_food_entry_recovery_observed.json').read_text(encoding='utf-8'))
    if metadata.get('activity')!=observed['expired_activity'] or block_reason(xml):return False
    return any(n.get('class')==observed['expired_webview_class']
               and n.get('text')==observed['expired_webview_text'] for n in visible_nodes(ET.fromstring(xml)))


def normal_native_food_picker(xml,metadata):
    """A normal food entry can restore its already-open public address picker."""
    from .probe import block_reason
    from .live_address import alphabetical_city_scope
    from .native_poi import visible_nodes
    cfg=food_profile()
    if metadata.get('activity')!=cfg['poi_activity'] or block_reason(xml):return False
    root=ET.fromstring(xml)
    if alphabetical_city_scope(root) is not None:return True
    return sum(n.get('resource-id')==cfg['address_input_id'] and
               n.get('text')==cfg['address_placeholder'] for n in visible_nodes(root))==1


def bind_food_flash(confirmation_id,flash_path:Path,city_code):
    from .evidence import ROOT as evidence_root
    xml,m=checked(flash_path,'directory_stages','directory_activity')
    found=rows('''SELECT lc.*,l.city_code,l.district_code,l.label,e.xml_path home_path,p.xml_path poi_path
        FROM location_channel_confirmations lc JOIN locations l ON l.id=lc.location_id
        JOIN evidence e ON e.id=lc.evidence_id JOIN evidence p ON p.id=lc.poi_evidence_id
        WHERE lc.id=? AND lc.channel='food' AND l.source='live_ui' AND l.city_code=?''',(confirmation_id,city_code))
    if len(found)!=1:raise ValueError('native_food_city_confirmation_required')
    receipt=found[0]
    if field(ET.fromstring(xml),profile()['flash_address_id'])!=receipt['label']:raise ValueError('native_food_flash_point_mismatch')
    home_path=evidence_root/receipt['home_path'];poi_path=evidence_root/receipt['poi_path']
    _,home=read_capture(home_path)
    age=(datetime.fromisoformat(m['observed_at'])-datetime.fromisoformat(home['observed_at'])).total_seconds()
    if home['device_id']!=m['device_id'] or not 0<=age<=900:raise ValueError('native_food_flash_device_or_window_mismatch')
    targets=rows("SELECT id FROM sampling_targets WHERE city_code=? AND district_code=? AND slot='commercial'",(city_code,receipt['district_code']))
    if len(targets)!=1:raise ValueError('native_food_sampling_target_required')
    proof=confirm_food_location(home_path,poi_path,receipt['location_id'],targets[0]['id'])
    if proof['confirmation_id']!=confirmation_id:raise ValueError('native_food_confirmation_identity_mismatch')
    key=digest('native-food-flash-chain',confirmation_id,flash_path.stem)
    with connect() as db:
        register_capture(db,flash_path,m)
        db.execute("INSERT OR IGNORE INTO flash_city_contexts VALUES(?,?,?,?,NULL,?,?,'native_food_flash_address_chain',0)",
                   (key,city_code,receipt['label'],m['device_id'],flash_path.stem,m['observed_at']))
        db.execute('INSERT OR IGNORE INTO flash_food_city_proofs VALUES(?,?)',(key,confirmation_id))
    return {'city_context_id':key,'city_code':city_code,'location_label':receipt['label'],
            'region_basis':'native_food_flash_address_chain','delivery_verified':False,
            'city_proof_basis':'native_food_confirmation_and_flash_same_public_point','native_food_confirmation_id':confirmation_id}


def bind_food_flash_search_readback(confirmation_id,directory_path,search_path,city_code):
    """Use a FULL normal search-header readback when directory says unknown.

    Never infer location from merchants, GPS or a prefix. The same fresh native
    food receipt and exact public label are required; delivery stays unverified.
    """
    from .flash_shops import SEARCH_ACTIVITY,LOCATION_ID
    directory,dm=read_capture(Path(directory_path));search,sm=read_capture(Path(search_path));cfg=profile()
    found=rows('''SELECT c.*,l.label,l.city_code,e.xml_path home_path FROM location_channel_confirmations c
        JOIN locations l ON l.id=c.location_id JOIN evidence e ON e.id=c.evidence_id
        WHERE c.id=? AND c.channel='food' AND l.source='live_ui' AND l.city_code=?''',(confirmation_id,city_code))
    if len(found)!=1:raise ValueError('native_food_city_confirmation_required')
    receipt=found[0];_,home=read_capture(ROOT/receipt['home_path'])
    for meta in (dm,sm):
        age=(datetime.fromisoformat(meta['observed_at'])-datetime.fromisoformat(home['observed_at'])).total_seconds()
        if (meta['channel']!='flash' or meta['device_id']!=home['device_id'] or meta['package']!=cfg['package_name']
            or meta['app_version']!=cfg['app_version'] or meta.get('action_error') or not 0<=age<=900):
            raise ValueError('flash_search_readback_context_mismatch')
    if (dm['activity']!=cfg['directory_activity'] or dm['stage'] not in cfg['directory_stages']
        or sm['activity']!=SEARCH_ACTIVITY or sm['stage'] not in {'flash_picker_readback_search_results','flash_liquor_search_results_loaded'}
        or field(ET.fromstring(directory),cfg['flash_address_id']) not in {'未知地址',receipt['label']}
        or field(ET.fromstring(search),LOCATION_ID)!=receipt['label']
        or not 0<=(datetime.fromisoformat(sm['observed_at'])-datetime.fromisoformat(dm['observed_at'])).total_seconds()<=900):
        raise ValueError('flash_search_full_address_readback_failed')
    key=digest('native-food-flash-search-readback',confirmation_id,Path(search_path).stem)
    with connect() as db:
        register_capture(db,Path(directory_path),dm);register_capture(db,Path(search_path),sm)
        db.execute("INSERT OR IGNORE INTO flash_city_contexts VALUES(?,?,?,?,NULL,?,?,'native_food_flash_address_chain',0)",
                   (key,city_code,receipt['label'],sm['device_id'],Path(search_path).stem,sm['observed_at']))
        db.execute('INSERT OR IGNORE INTO flash_food_city_proofs VALUES(?,?)',(key,confirmation_id))
    return {'city_context_id':key,'city_code':city_code,'location_label':receipt['label'],
            'region_basis':'native_food_flash_address_chain','delivery_verified':False,
            'city_proof_basis':'native_food_confirmation_and_flash_search_full_address',
            'native_food_confirmation_id':confirmation_id,'directory_address_unknown':True,
            'directory_evidence_id':Path(directory_path).stem,'search_readback_evidence_id':Path(search_path).stem}


def open_public_service(destination):
    from appium import webdriver
    from appium.options.android import UiAutomator2Options
    from .live_address import FoodNativeAddressUI,xpath_literal
    uris={'food':'imeituan://www.meituan.com/takeout/homepage',
          'flash':'imeituan://www.meituan.com/takeout/supermarket/flashbuy/home'}
    if destination not in uris:raise ValueError('unknown_public_service')
    cfg=profile();uri=cfg.get('public_food_home_uri')
    if destination=='food' and uri!=uris['food']:raise ValueError('public_service_uri_not_observed')
    device=os.environ['ANDROID_UDID']
    with device_lock(device):
        assert_device_allowed(device)
        version=re.search(r'versionName=(\S+)',command(['adb','-s',device,'shell','dumpsys','package',cfg['package_name']])['output'])
        if not version or version.group(1)!=cfg['app_version']:raise ValueError('unobserved_app_version')
        driver=connect_device(os.getenv('APPIUM_URL','http://127.0.0.1:4723'),options=UiAutomator2Options().load_capabilities({
            'platformName':'Android','appium:automationName':'UiAutomator2','appium:udid':device,
            'appium:autoLaunch':False,'appium:noReset':True,'appium:newCommandTimeout':90}))
        try:
            driver.update_settings({'waitForIdleTimeout':2000,'disableIdLocatorAutocompletion':True})
            ui=FoodNativeAddressUI(driver,device,cfg['app_version'],capture_channel=destination)
            origin_xml,origin=ui.snapshot('public_service_navigation_origin')
            def return_known_flash_pages(xml,metadata):
                known={cfg['directory_activity'],cfg.get('food_flash_resume_search_activity')}-{None}
                for _ in range(3):
                    if metadata['activity']==food_profile()['home_activity']:break
                    if metadata['activity'] not in known and not normal_native_food_picker(xml,metadata):break
                    assert_device_allowed(device);driver.back();time.sleep(2)
                    xml,metadata=ui.snapshot('public_food_returned_from_known_flash_page')
                return xml,metadata
            if destination=='food':
                origin_xml,origin=return_known_flash_pages(origin_xml,origin)
            if destination=='food' and origin['activity']==food_profile()['home_activity']:
                return {'status':'food_home','capture_path':str(ui.last_path),'entry_basis':'already_observed_native_food_home'}
            recovery=json.loads((ROOT/'config/selectors/meituan_food_entry_recovery_observed.json').read_text(encoding='utf-8'))
            if destination=='food' and recovery['app_version']!=cfg['app_version']:
                raise ValueError('unobserved_food_recovery_version')
            def normal_food_entry(metadata):
                if metadata['activity']!=cfg['main_activity']:return False
                if recovery['app_version']!=cfg['app_version']:raise ValueError('unobserved_food_recovery_version')
                selector='new UiSelector().description('+json.dumps(recovery['food_entry_description'],ensure_ascii=False)+').className('+json.dumps(recovery['food_entry_class'])+')'
                matches=driver.find_elements('-android uiautomator',selector)
                if len(matches)>1:raise ValueError('native_food_entry_not_unique')
                if not matches:return False
                ui.mutate('-android uiautomator',selector,'chengdu_food_entry',cfg['main_activity'])
                return True
            if destination=='food':
                if not normal_food_entry(origin):
                    result=command(['adb','-s',device,'shell','cmd','package','resolve-activity','--user','0',
                        '-a','android.intent.action.VIEW','-d',uri,'-p',cfg['package_name']])
                    if not result['ok'] or re.findall(r'\bexported=(true|false)\b',result['output'])!=['true']:raise ValueError('public_service_entry_not_exported')
                    assert_device_allowed(device)
                    result=command(['adb','-s',device,'shell','am','start','-a','android.intent.action.VIEW','-d',uri,'-p',cfg['package_name']])
                    if not result['ok']:raise ValueError('public_service_entry_failed')
            else:
                if origin['activity']!=food_profile()['home_activity']:raise ValueError('native_food_home_required_for_flash_entry')
                selector='//*[@resource-id='+xpath_literal(cfg['food_flash_entry_card_id'])+'][@clickable="true"][.//*[@resource-id='+xpath_literal(cfg['food_flash_entry_label_id'])+'][@text='+xpath_literal(cfg['food_flash_entry_label'])+']]'
                ui.mutate('xpath',selector,'native_food_flash_directory',food_profile()['home_activity'])
            expected=food_profile()['home_activity'] if destination=='food' else cfg['directory_activity']
            stage='public_food_home_entry_observed' if destination=='food' else 'native_food_flash_directory'
            time.sleep(4)
            expired_back_used=False
            for attempt in range(5):
                xml,m=ui.snapshot(stage)
                if m['activity']==expected:break
                if destination=='food' and normal_native_food_picker(xml,m):
                    xml,m=return_known_flash_pages(xml,m)
                    if m['activity']==expected:break
                    if normal_food_entry(m):
                        time.sleep(2);xml,m=ui.snapshot(stage)
                        if m['activity']==expected:break
                if destination=='flash' and normal_native_food_picker(xml,m):
                    return {'status':'flash_address_picker','capture_path':str(ui.last_path),
                            'category_available':False,'entry_basis':'normal_food_flash_entry_restored_public_picker'}
                if destination=='food' and not expired_back_used and expired_food_marketing_page(xml,m):
                    expired_back_used=True
                    assert_device_allowed(device);driver.back();time.sleep(2)
                    xml,m=ui.snapshot('expired_marketing_returned_to_native')
                    if m['activity']==expected:break
                    if not normal_food_entry(m):raise ValueError('expired_activity_requires_normal_food_home')
                    time.sleep(4);xml,m=ui.snapshot(stage)
                    if m['activity']==expected:break
                    if attempt==4:raise ValueError('public_service_activity_not_ready')
                    continue
                if (destination=='flash' and attempt==0
                    and m['activity']==cfg.get('food_flash_resume_search_activity')):
                    # The normal supermarket entry can restore its old search
                    # activity. Back once, then require the directory and full
                    # selected public point to be read back below.
                    assert_device_allowed(device)
                    driver.back();time.sleep(4)
                    xml,m=ui.snapshot(stage)
                    if m['activity']==expected:break
                if attempt==4:raise ValueError('public_service_activity_not_ready')
                time.sleep(2)
            if m['activity']!=expected:raise ValueError('public_service_activity_not_ready')
            if destination=='food':return {'status':'food_home','capture_path':str(ui.last_path)}
            selector='new UiSelector().text("名酒精酿").className("android.widget.TextView")'
            topics=driver.find_elements('-android uiautomator',selector)
            if len(topics)>1:raise ValueError('flash_specialist_category_not_unique')
            category_available=bool(topics)
            if category_available:
                stage='native_food_flash_specialist_category'
                xml,m=ui.mutate('-android uiautomator',selector,stage,cfg['directory_activity'])
            for attempt in range(5):
                if normal_native_food_picker(xml,m):
                    return {'status':'flash_address_picker','capture_path':str(ui.last_path),
                            'category_available':False,'entry_basis':'specialist_category_restored_public_picker'}
                location=field(ET.fromstring(xml),cfg['flash_address_id'])
                if location and location not in {'定位中','定位中...','定位中…','未知地址'}:break
                if attempt==4:raise ValueError('flash_public_point_not_ready')
                time.sleep(2);xml,m=ui.snapshot(stage)
                if m['activity']!=expected and not normal_native_food_picker(xml,m):raise ValueError('flash_activity_changed')
            return {'status':'flash_directory','capture_path':str(ui.last_path),'category_available':category_available}
        finally:driver.quit()


def finish_restored_flash_picker(confirmation_id,city_code):
    """Select the SAME verified public POI in the normally restored Flash picker.

    This is not a second route after a refusal: every snapshot/gate check must
    pass, and the original food proof and 900-second window remain mandatory.
    """
    from appium import webdriver
    from appium.options.android import UiAutomator2Options
    from .live_address import FoodNativeAddressUI
    from .native_poi import normalize_public_address
    cfg=profile();device=os.environ['ANDROID_UDID']
    receipts=rows('''SELECT l.label,l.address,l.city_code,l.district_code,e.xml_path
        FROM location_channel_confirmations c JOIN locations l ON l.id=c.location_id
        JOIN evidence e ON e.id=c.evidence_id WHERE c.id=? AND c.channel='food' AND l.city_code=?''',
        (confirmation_id,city_code))
    if len(receipts)!=1:raise ValueError('flash_picker_requires_native_food_receipt')
    receipt=receipts[0];_,proof=read_capture(ROOT/receipt['xml_path'])
    from datetime import timezone
    age=(datetime.now(timezone.utc)-datetime.fromisoformat(proof['observed_at'])).total_seconds()
    if proof['device_id']!=device or not 0<=age<=900:raise ValueError('flash_picker_food_proof_not_fresh')
    cities=rows("SELECT name FROM areas WHERE code=? AND level='city'",(city_code,))
    if len(cities)!=1:raise ValueError('flash_picker_city_not_unique')
    with device_lock(device):
        assert_device_allowed(device)
        driver=connect_device(os.getenv('APPIUM_URL','http://127.0.0.1:4723'),options=UiAutomator2Options().load_capabilities({
            'platformName':'Android','appium:automationName':'UiAutomator2','appium:udid':device,
            'appium:noReset':True,'appium:autoLaunch':False,'appium:newCommandTimeout':90}))
        try:
            driver.update_settings({'waitForIdleTimeout':2000,'disableIdLocatorAutocompletion':True})
            ui=FoodNativeAddressUI(driver,device,cfg['app_version'],capture_channel='flash')
            xml,meta=ui.snapshot('flash_restored_public_picker_preflight')
            if not normal_native_food_picker(xml,meta):raise ValueError('flash_restored_picker_not_observed')
            ui.open_picker();screen=ui.capture()
            if screen.city_code!=city_code:ui.select_city(city_code,cities[0]['name']);screen=ui.capture()
            if screen.city_code!=city_code:raise ValueError('flash_picker_city_readback_mismatch')
            ui.search(receipt['label']);screen=ui.capture()
            candidates=[c for c in screen.candidates if c.label==receipt['label'] and c.city_code==city_code
                        and c.district_code==receipt['district_code'] and
                        normalize_public_address(c.address)==normalize_public_address(receipt['address'])]
            if len(candidates)!=1:raise ValueError('flash_picker_same_public_point_not_unique')
            ui.choose(candidates[0].key)
            xml,meta=ui.snapshot('native_food_flash_directory')
            if meta['activity']!=cfg['directory_activity']:
                raise ValueError('flash_picker_directory_readback_failed')
            category_selector='new UiSelector().text("名酒精酿").className("android.widget.TextView")'
            category_nodes=driver.find_elements('-android uiautomator',category_selector)
            if len(category_nodes)>1:raise ValueError('flash_specialist_category_not_unique')
            if category_nodes:
                xml,meta=ui.mutate('-android uiautomator',category_selector,'native_food_flash_specialist_category',cfg['directory_activity'])
            if meta['activity']==cfg['directory_activity'] and field(ET.fromstring(xml),cfg['flash_address_id'])=='未知地址':
                raise FlashAddressReadbackPending(ui.last_path)
            if meta['activity']!=cfg['directory_activity'] or field(ET.fromstring(xml),cfg['flash_address_id'])!=receipt['label']:
                raise ValueError('flash_picker_directory_readback_failed')
            return {'status':'flash_directory','capture_path':str(ui.last_path),'category_available':bool(category_nodes),
                    'entry_basis':'same_public_point_selected_in_restored_flash_picker'}
        finally:driver.quit()


def native_flash_after_food(confirmation_id,city_code):
    entry=open_public_service('flash')
    if entry['status']=='flash_address_picker':entry=finish_restored_flash_picker(confirmation_id,city_code)
    return {**bind_food_flash(confirmation_id,Path(entry['capture_path']),city_code),
            'category_available':entry['category_available']}


def search_restored_flash_address(confirmation_id,city_code,query):
    """Normal search UI supplies the full address; unknown is never accepted."""
    from appium import webdriver
    from appium.options.android import UiAutomator2Options
    from .live_address import FoodNativeAddressUI
    from .flash_shops import SEARCH_ACTIVITY,record_shop_results,parse_shop_results
    cfg=profile();device=os.environ['ANDROID_UDID']
    with device_lock(device):
        assert_device_allowed(device)
        driver=connect_device(os.getenv('APPIUM_URL','http://127.0.0.1:4723'),options=UiAutomator2Options().load_capabilities({
            'platformName':'Android','appium:automationName':'UiAutomator2','appium:udid':device,
            'appium:noReset':True,'appium:autoLaunch':False,'appium:newCommandTimeout':90}))
        try:
            driver.update_settings({'waitForIdleTimeout':2000,'disableIdLocatorAutocompletion':True})
            ui=FoodNativeAddressUI(driver,device,cfg['app_version'],capture_channel='flash')
            _,meta=ui.snapshot('native_food_flash_directory');origin=ui.last_path
            if meta['activity']!=cfg['directory_activity']:raise ValueError('readback_requires_normal_directory')
            ui.mutate('id','com.sankuai.meituan:id/mlw','flash_liquor_search_open',cfg['directory_activity'])
            guide='com.sankuai.waimai.store.search.ui.searchguide.SGSearchGuideActivity'
            ui.mutate('id','com.sankuai.meituan:id/search_edit_text','flash_liquor_search_query',guide,text=query)
            ui.mutate('id','com.sankuai.meituan:id/search_button','flash_picker_readback_search_results',guide)
            xml,meta=ui.snapshot('flash_liquor_search_results_loaded')
            if meta['activity']!=SEARCH_ACTIVITY:raise ValueError('normal_search_not_loaded')
            context=bind_food_flash_search_readback(confirmation_id,origin,ui.last_path,city_code)
            report=record_shop_results(context['city_context_id'],ui.last_path,query)
            return context,{'city_context_id':context['city_context_id'],'query':query,'pages':1,
                'evidence_ids':[ui.last_path.stem],'status':'partial',**report,
                'target_store_visible':any(c['shop_name_raw']==query for c in parse_shop_results(xml))}
        finally:driver.quit()
