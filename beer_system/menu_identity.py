"""Reveal a collapsed store header before accepting menu/cart identity."""
import time
import hashlib
import json
from pathlib import Path
from datetime import datetime
import xml.etree.ElementTree as ET
from .retail_observations import parse_retail_header
from .flash_store_menu import sidebar_scope,menu_visible_bottom
from .device_gate import assert_device_allowed
from .live_address import xpath_literal
from .device_session import device_session_pool
from .evidence import read_capture


def menu_screen_fingerprint(xml):
    # Include all exposed app nodes: a new modal or changed viewport invalidates
    # continuity. Focus/index bookkeeping is excluded; identity is never guessed
    # from similar product names or an abbreviated storefront title.
    nodes=[tuple(n.get(k,'') for k in ['class','text','content-desc','bounds','resource-id'])
           for n in ET.fromstring(xml).iter()]
    return hashlib.sha256(json.dumps(nodes,ensure_ascii=False).encode()).hexdigest()


def _menu_chain(store,device,proof_path,last_path):
    from .detail_item_ui import empty_menu_baseline,empty_menu_footer_baseline,MENU
    proof_xml,proof=read_capture(Path(proof_path));last_xml,last=read_capture(Path(last_path))
    if any(m.get('activity')!=MENU or m.get('device_id')!=device or m.get('action_error') for m in [proof,last]):
        raise ValueError('menu_continuity_wrong_activity_or_device')
    if any(proof.get(k)!=last.get(k) for k in ['package','app_version']):raise ValueError('menu_continuity_context_changed')
    if not 0<=(datetime.fromisoformat(last['observed_at'])-datetime.fromisoformat(proof['observed_at'])).total_seconds()<=900:
        raise ValueError('menu_continuity_window_expired')
    empty_menu_baseline(proof_xml,Path(proof_path).stem,store)
    empty_menu_footer_baseline(last_xml,Path(last_path).stem)
    return last_xml,last


def remember_menu_continuity(driver,device,store,proof_path,last_path):
    pool=device_session_pool(driver)
    if pool is None:return
    _menu_chain(store,device,proof_path,last_path)
    pool.menu_continuity={'store':store,'device':device,'proof_path':str(proof_path),'last_path':str(last_path)}


def menu_continuity_identity(driver,device,store,current_path):
    pool=device_session_pool(driver);chain=pool.menu_continuity if pool is not None else None
    if not chain or chain['store']!=store or chain['device']!=device:return None
    last_xml,last=_menu_chain(store,device,chain['proof_path'],chain['last_path'])
    current_xml,current=read_capture(Path(current_path))
    if any(current.get(k)!=last.get(k) for k in ['activity','device_id','package','app_version']):return None
    if current.get('action_error'):return None
    elapsed=(datetime.fromisoformat(current['observed_at'])-datetime.fromisoformat(last['observed_at'])).total_seconds()
    age=(datetime.fromisoformat(current['observed_at'])-datetime.fromisoformat(
        read_capture(Path(chain['proof_path']))[1]['observed_at'])).total_seconds()
    if not 0<=elapsed<=900 or not 0<=age<=900:return None
    if menu_screen_fingerprint(current_xml)!=menu_screen_fingerprint(last_xml):return None
    from .detail_item_ui import empty_menu_footer_baseline
    empty_menu_footer_baseline(current_xml,Path(current_path).stem)
    return Path(chain['proof_path'])


def restore_full_menu_header(driver,ui,device,store,xml,meta):
    for attempt in range(3):
        try:
            header=parse_retail_header(xml)
        except ValueError as error:
            if str(error)!='retail_shop_header_unverified':raise
        else:
            if header['shop_name_raw']!=store:raise ValueError('menu_wrong_store_full_header')
            return xml,meta
        if attempt==2:raise ValueError('collapsed_store_header_not_restored')
        if meta['activity']!='com.meituan.msc.modules.container.MSCActivity':raise ValueError('header_restore_wrong_activity')
        side=sidebar_scope(xml)
        if side is None:raise ValueError('header_restore_sidebar_not_unique')
        selector='//*[@class="android.widget.ScrollView"][@bounds='+xpath_literal(side.get('bounds'))+']'
        controls=driver.find_elements('xpath',selector)
        if len(controls)!=1:raise ValueError('header_restore_control_not_unique')
        rect=controls[0].rect;height=min(rect['height'],menu_visible_bottom(xml)-rect['y'])
        if height<160:raise ValueError('header_restore_control_occluded')
        assert_device_allowed(device)
        driver.execute_script('mobile: scrollGesture',{'left':int(rect['x']+rect['width']*.15),
            'top':int(rect['y']+height*.05),'width':int(rect['width']*.7),'height':int(height*.8),
            'direction':'up','percent':.8})
        time.sleep(3);xml,meta=ui.snapshot('item_details_restore_full_store_header')
    raise ValueError('collapsed_store_header_not_restored')
