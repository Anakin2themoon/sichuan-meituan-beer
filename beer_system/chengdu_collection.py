"""Bounded public-point Chengdu alcohol pilot; never claims a city-wide census."""
import json
import os
import time
from pathlib import Path
from typing import Any
from .device_lock import device_lock
from .device_gate import assert_device_allowed
from .live_address import FoodNativeAddressUI,run_food_address,public_search_scope,alphabetical_city_scope
from .location_navigation import AddressTarget,NavigationStop
from .flash_alcohol import bind_visible_city,collect_visible_flash,profile,field
from .store import rows


def observed_overseas_main(xml,cfg):
    import xml.etree.ElementTree as ET
    from .native_poi import visible_nodes
    root=ET.fromstring(xml);nodes=list(visible_nodes(root))
    cities=[n.get('text') for n in nodes if n.get('resource-id')=='com.sankuai.meituan:id/city_name']
    texts={n.get('text') or n.get('content-desc') or '' for n in nodes}
    consent=any(any(word in t for word in ('用户协议','隐私政策','同意并继续')) for t in texts)
    return (len(cities)==1 and cities[0] in cfg.get('overseas_main_city_labels',[]) and
            {'购物/商场','当地玩乐','奢侈品'}<=texts and not consent)


def route_to_food():
    return navigate('food')


def navigate(destination,city_code='510100'):
    from appium import webdriver
    from appium.options.android import UiAutomator2Options
    from .diagnostics import command
    import re
    cfg=profile();device=os.environ['ANDROID_UDID']
    with device_lock(device):
        assert_device_allowed(device)
        version=re.search(r'versionName=(\S+)',command(['adb','-s',device,'shell','dumpsys','package',cfg['package_name']])['output'])
        if not version or version.group(1)!=cfg['app_version']:raise ValueError('unobserved_app_version')
        opts=UiAutomator2Options().load_capabilities({'platformName':'Android','appium:automationName':'UiAutomator2',
             'appium:udid':device,'appium:noReset':True,'appium:newCommandTimeout':90})
        driver=webdriver.Remote(os.getenv('APPIUM_URL','http://127.0.0.1:4723'),options=opts)
        try:
            driver.update_settings({'waitForIdleTimeout':2000,'disableIdLocatorAutocompletion':True})
            ui=FoodNativeAddressUI(driver,device,version.group(1),capture_channel='flash' if destination=='flash' else 'food')
            def route_snapshot(stage):
                launchers={'com.google.android.apps.nexuslauncher','com.android.launcher3'}
                if driver.current_package in launchers:
                    try:ui.snapshot(stage)
                    except NavigationStop as stopped:
                        if stopped.reason!='unexpected_package':raise
                    if driver.current_package not in launchers:raise ValueError('unexpected_package')
                    assert_device_allowed(device)
                    launched=command(['adb','-s',device,'shell','am','start','-n',cfg['package_name']+'/'+cfg['main_activity']])
                    if not launched['ok']:raise ValueError('known_main_launch_failed')
                    time.sleep(4)
                return ui.snapshot(stage)
            xml,m=route_snapshot('chengdu_route_preflight')
            if m['package']!=cfg['package_name']:raise ValueError('unexpected_package')
            search_activities={'com.sankuai.waimai.store.search.ui.GlobalSearchActivity',
                'com.sankuai.waimai.store.search.ui.searchguide.SGSearchGuideActivity'}
            for _ in range(3):
                if m['activity'] not in search_activities:break
                assert_device_allowed(device);driver.back();time.sleep(4)
                xml,m=route_snapshot('flash_normal_search_closed')
            if destination=='food' and m['activity']==ui.cfg['poi_activity']:
                import xml.etree.ElementTree as ET
                if alphabetical_city_scope(ET.fromstring(xml)) is not None:
                    return {'status':'public_city_picker'}
                # Recover only an observed public address search, never an
                # arbitrary mini-program or a verification page.
                for _ in range(2):
                    if public_search_scope(ET.fromstring(xml),ui.cfg) is None:break
                    assert_device_allowed(device);driver.back();time.sleep(4)
                    xml,m=ui.snapshot('city_public_search_closed')
                    if m['activity']!=ui.cfg['poi_activity']:break
            if destination=='food' and m['activity']==ui.cfg['home_activity']:return {'status':'food_home'}
            if m['activity'] in {ui.cfg['home_activity'],cfg['directory_activity']}:
                assert_device_allowed(device);driver.back();time.sleep(4)
                xml,m=route_snapshot('chengdu_route_after_back')
                if m['package']!=cfg['package_name']:raise ValueError('unexpected_package')
            if m['activity']!=cfg['main_activity']:raise ValueError('main_home_required_for_route')
            if destination=='food':
                selector='new UiSelector().description("外卖").className("android.view.View")'
                if not driver.find_elements('-android uiautomator',selector) and observed_overseas_main(xml,cfg):
                    uri=cfg.get('public_food_home_uri')
                    if uri!='imeituan://www.meituan.com/takeout/homepage':raise ValueError('public_food_entry_not_whitelisted')
                    resolved=command(['adb','-s',device,'shell','cmd','package','resolve-activity','--user','0',
                        '-a','android.intent.action.VIEW','-d',uri,'-p',cfg['package_name']])
                    if not resolved['ok'] or re.findall(r'\bexported=(true|false)\b',resolved['output'])!=['true']:
                        raise ValueError('public_food_entry_not_exported')
                    assert_device_allowed(device)
                    opened=command(['adb','-s',device,'shell','am','start','-a','android.intent.action.VIEW','-d',uri,'-p',cfg['package_name']])
                    if not opened['ok']:raise ValueError('public_food_entry_failed')
                    time.sleep(4);_,entry=ui.snapshot('public_food_home_entry_observed')
                    if entry['activity']!=ui.cfg['home_activity']:raise ValueError('public_food_home_not_visible')
                    return {'status':'food_home','entry_basis':'installed_exported_public_uri'}
                ui.mutate('-android uiautomator',selector,'chengdu_food_entry',cfg['main_activity'])
                return {'status':'food_home'}
            ui.snapshot('alcohol_retail_main_home');main_path=ui.last_path
            selector='new UiSelector().description("闪购").className("android.view.View")'
            xml,m=ui.mutate('-android uiautomator',selector,'alcohol_flash_directory',cfg['main_activity'])
            import xml.etree.ElementTree as ET
            selector='new UiSelector().text("名酒精酿").className("android.widget.TextView")'
            topics=driver.find_elements('-android uiautomator',selector)
            if len(topics)>1:raise ValueError('flash_specialist_category_not_unique')
            category_available=bool(topics)
            if category_available:
                xml,m=ui.mutate('-android uiautomator',selector,'alcohol_specialist_category',cfg['directory_activity'])
            directory_stage='alcohol_specialist_category' if category_available else 'alcohol_flash_directory'
            for attempt in range(5):
                address=field(ET.fromstring(xml),cfg['flash_address_id'])
                if address and address not in {'定位中...','定位中…','定位中','未知地址'}:break
                if attempt==4:raise ValueError('flash_address_not_ready')
                time.sleep(2);xml,m=ui.snapshot(directory_stage)
                if m['activity']!=cfg['directory_activity']:raise ValueError('flash_activity_changed')
            return {**bind_visible_city(main_path,ui.last_path,city_code),'category_available':category_available}
        finally:driver.quit()


def collect_known_chengdu_points(location_ids,output:Path,page_limit=8):
    if not 1<=len(location_ids)<=4 or len(set(location_ids))!=len(location_ids):raise ValueError('known_point_limit_requires_1_to_4')
    places=[]
    for key in location_ids:
        found=rows('''SELECT DISTINCT l.*,a.name district_name FROM locations l
          JOIN location_channel_confirmations lc ON lc.location_id=l.id JOIN areas a ON a.code=l.district_code
          WHERE l.id=? AND l.city_code='510100' AND l.source='live_ui' ''',(key,))
        if len(found)!=1:raise ValueError('previously_verified_chengdu_public_point_required')
        places.append(found[0])
    progress:dict[str,Any]={'status':'running','points':[],'full_chengdu_coverage':False,'auto_retry':False,'auto_running':True}
    output.parent.mkdir(parents=True,exist_ok=True)
    def save():
        temporary=output.with_suffix(output.suffix+'.tmp')
        temporary.write_text(json.dumps(progress,ensure_ascii=False,indent=2),encoding='utf-8')
        temporary.replace(output)
    for place in places:
        step={'location_label':place['label'],'district_code':place['district_code'],'stage':'native_address'}
        progress['points'].append(step);save()
        try:
            assert_device_allowed(os.environ['ANDROID_UDID'])
            route_to_food()
            address=run_food_address(AddressTarget('510100','成都市',place['district_code'],place['district_name'],place['label'],'food'))
            step['address']=address;save()
            if address['status']!='address_confirmed':
                progress['status']=address['status'];break
            step['stage']='flash_city_readback';save()
            binding=navigate('flash');step['binding']=binding;save()
            step['stage']='alcohol_beer_feed';save()
            result=collect_visible_flash(binding['city_context_id'],page_limit)
            step['collection']=result;save()
            if result['status']!='partial':progress['status']=result['status'];break
        except Exception as error:
            try:assert_device_allowed(os.environ['ANDROID_UDID']);status='needs_review'
            except RuntimeError:status='blocked'
            step['error_type']=type(error).__name__
            step['reason']=str(error) if isinstance(error,(ValueError,NavigationStop)) else 'inspect_local_evidence'
            progress['status']=status;save();break
    if progress['status']=='running':progress['status']='partial'
    progress['auto_running']=False
    save()
    return progress
