"""Flash shop menu evidence linked to a visible branch search result.

AX does not expose the image price badges in this layout. Amounts stay in
price-review data until those conditions have been independently reviewed.
"""
import json
import re
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from typing import Any
import xml.etree.ElementTree as ET
from .evidence import read_capture,register_capture
from .retail_observations import parse_retail_header,parse_retail_cards,profile
from .normalizer import money
from .store import rows,connect,digest
from .native_poi import visible_nodes


def is_store_product_name(value):
    """A clipped card can start with a price/quantity row instead of its title."""
    return bool(value and not re.match(r'^(?:[¥￥]|(?:买|前|第)\s*\d+\s*(?:瓶|罐|听|件|桶)\s*[¥￥]|月售\s*\d|每(?:瓶|罐|听|件|桶)[¥￥]|仅剩\d|\d+人想买$|\d+(?:瓶|罐|听|件|桶)总价[¥￥]|酒精度[:：]|保质期[:：]|不冰必赔$|不参加神券优惠$|选规格$|加入购物车$)',value))


def sidebar_scope(xml):
    root=ET.fromstring(xml);nodes=list(visible_nodes(root));rects={}
    for node in nodes:
        numbers=re.findall(r'-?\d+',node.get('bounds') or '')
        if len(numbers)==4:rects[node]=tuple(map(int,numbers))
    screen_width=max((r[2] for r in rects.values()),default=0)
    if screen_width<=0:return None
    sidebars=[n for n in nodes if n.get('class')=='android.widget.ScrollView' and n.get('scrollable')=='true' and n in rects
        and rects[n][0]<=screen_width*.1 and 0<rects[n][2]-rects[n][0]<=screen_width*.4]
    return sidebars[0] if len(sidebars)==1 else None


def sidebar_categories(xml):
    sidebar=sidebar_scope(xml)
    if sidebar is None:return []
    labels=[]
    for n in visible_nodes(sidebar):
        text=(n.get('text') or '').strip()
        if n.get('class')=='android.widget.TextView' and text and len(text)<=50 and text not in labels:labels.append(text)
    return labels


def menu_visible_bottom(xml):
    """Exclude the observed full-width coupon/checkout overlays from gestures."""
    root=ET.fromstring(xml);rects=[]
    for node in visible_nodes(root):
        numbers=re.findall(r'-?\d+',node.get('bounds') or '')
        if len(numbers)==4:rects.append((node,tuple(map(int,numbers))))
    width=max((b[2] for _,b in rects),default=0);height=max((b[3] for _,b in rects),default=0)
    overlays=[b[1] for node,b in rects if node.get('class')=='android.view.ViewGroup'
              and b[0]<=width*.05 and b[2]>=width*.95 and b[1]>height*.6 and 0<b[3]-b[1]<height*.3]
    return min(overlays,default=height)


def navigable_sidebar_categories(xml):
    sidebar=sidebar_scope(xml)
    if sidebar is None:return []
    bounds=tuple(map(int,re.findall(r'-?\d+',sidebar.get('bounds') or '')))
    if len(bounds)!=4:return []
    bottom=min(bounds[3],menu_visible_bottom(xml));labels=[]
    for node in visible_nodes(sidebar):
        text=(node.get('text') or '').strip();r=tuple(map(int,re.findall(r'-?\d+',node.get('bounds') or '')))
        if (node.get('class')=='android.widget.TextView' and text and len(text)<=50 and len(r)==4
            and bounds[0]<=r[0]<r[2]<=bounds[2] and bounds[1]<=r[1]<r[3]<=bottom and text not in labels):
            labels.append(text)
    return labels


def product_menu_scope(xml):
    """Observed right product pane, excluding horizontal filters and tiny lists."""
    root=ET.fromstring(xml);sidebar=sidebar_scope(xml)
    if sidebar is None:return None
    side=tuple(map(int,re.findall(r'-?\d+',sidebar.get('bounds') or '')))
    if len(side)!=4:return None
    rects=[tuple(map(int,re.findall(r'-?\d+',n.get('bounds') or ''))) for n in visible_nodes(root)]
    screen_width=max((b[2] for b in rects if len(b)==4),default=0)
    candidates=[]
    for node in visible_nodes(root):
        if node.get('class',node.tag)!='androidx.recyclerview.widget.RecyclerView':continue
        b=tuple(map(int,re.findall(r'-?\d+',node.get('bounds') or '')))
        if len(b)==4 and b[0]>=side[2] and b[2]-b[0]>=screen_width*.5 and b[3]-b[1]>(b[2]-b[0])*.5:
            candidates.append((node,b))
    outer=[n for n,b in candidates if not any(other is not n and
        r[0]<=b[0] and r[1]<=b[1] and r[2]>=b[2] and r[3]>=b[3] and r!=b for other,r in candidates)]
    return outer[0] if len(outer)==1 else None


def parse_store_cards(xml):
    scope=product_menu_scope(xml)
    if scope is None:
        root=ET.fromstring(xml)
        if sidebar_scope(xml) is not None and sum(n.get('class',n.tag)=='androidx.recyclerview.widget.RecyclerView' for n in visible_nodes(root))>1:
            return []
        return parse_retail_cards(xml)
    listing=deepcopy(scope)
    for parent in list(listing.iter()):
        for child in list(parent):
            if child.get('class',child.tag)=='androidx.recyclerview.widget.RecyclerView':parent.remove(child)
    root=ET.Element('hierarchy');root.append(listing)
    return parse_retail_cards(ET.tostring(root,encoding='unicode'))


def checked_menu(path,stages):
    xml,m=read_capture(path);cfg=profile()
    if (m['channel']!='flash' or m['package']!=cfg['package_name'] or m['app_version']!=cfg['app_version'] or
        m['activity']!=cfg['activity'] or m.get('stage') not in stages or m.get('action_error')):
        raise ValueError('flash_store_capture_unverified')
    return xml,m


def bind_store_entry(discovery_id,path:Path,*,merchant_scope='specialist'):
    from .merchant_focus import merchant_scope_allows
    xml,m=checked_menu(path,{'flash_liquor_store_entry'})
    found=rows('''SELECT d.*,c.device_id FROM flash_shop_discoveries d
        JOIN flash_city_contexts c ON c.id=d.city_context_id WHERE d.id=?''',(discovery_id,))
    if len(found)!=1 or not merchant_scope_allows(found[0]['shop_name_raw'],merchant_scope):raise ValueError('specialist_shop_discovery_required')
    d=found[0];elapsed=(datetime.fromisoformat(m['observed_at'])-datetime.fromisoformat(d['observed_at'])).total_seconds()
    if m['device_id']!=d['device_id'] or not 0<=elapsed<=900:raise ValueError('store_entry_navigation_window_mismatch')
    header=parse_retail_header(xml)
    if header['shop_name_raw']!=d['shop_name_raw']:raise ValueError('store_entry_full_name_mismatch')
    key=digest('flash-store-session',discovery_id,path.stem)
    with connect() as db:
        register_capture(db,path,m)
        db.execute('INSERT OR IGNORE INTO flash_store_sessions(id,discovery_id,entry_evidence_id,observed_at,shop_name_raw) VALUES(?,?,?,?,?)',
                   (key,discovery_id,path.stem,m['observed_at'],header['shop_name_raw']))
        for label in sidebar_categories(xml):
            db.execute('INSERT OR IGNORE INTO flash_store_categories(session_id,category_raw,evidence_id,observed_at) VALUES(?,?,?,?)',
                       (key,label,path.stem,m['observed_at']))
    return {'session_id':key,'shop_name_raw':header['shop_name_raw'],'all_categories_verified':False,'all_variants_verified':False}


def record_store_page(session_id,path:Path,category=None,*,_locked_continuation=False):
    xml,m=checked_menu(path,{'flash_liquor_store_entry','flash_liquor_menu_scroll','flash_liquor_menu_category'})
    found=rows('''SELECT s.*,c.device_id FROM flash_store_sessions s JOIN flash_shop_discoveries d ON d.id=s.discovery_id
        JOIN flash_city_contexts c ON c.id=d.city_context_id WHERE s.id=?''',(session_id,))
    if len(found)!=1:raise ValueError('flash_store_session_required')
    session=found[0];elapsed=(datetime.fromisoformat(m['observed_at'])-datetime.fromisoformat(session['observed_at'])).total_seconds()
    if m['device_id']!=session['device_id'] or not 0<=elapsed<=900:raise ValueError('store_page_navigation_window_mismatch')
    if not _locked_continuation and parse_retail_header(xml)['shop_name_raw']!=session['shop_name_raw']:
        raise ValueError('store_page_full_name_mismatch')
    parsed=parse_store_cards(xml);cards=[c for c in parsed if is_store_product_name(c['product_name_raw'])]
    with connect() as db:
        register_capture(db,path,m)
        for label in sidebar_categories(xml):
            db.execute('INSERT OR IGNORE INTO flash_store_categories(session_id,category_raw,evidence_id,observed_at) VALUES(?,?,?,?)',
                       (session_id,label,path.stem,m['observed_at']))
        for card in cards:
            secondary=card['secondary_prices'];original=None
            if len(secondary)==1:original=money(secondary[0].lstrip('¥￥'))
            semantics=(card['price_semantics'] if card['price_semantics'] in {'quantity_limited_display','multi_buy_unit_display','conditional_not_qualified'}
                       else 'menu_display_requires_visual_price_review')
            db.execute('''INSERT INTO flash_store_products VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET display_amount=excluded.display_amount,original_amount=excluded.original_amount,
                display_price_raw=excluded.display_price_raw,price_semantics=excluded.price_semantics,
                sales_raw=excluded.sales_raw,variant_trigger_visible=excluded.variant_trigger_visible,
                secondary_prices_json=excluded.secondary_prices_json''',
                (digest('flash-store-product',session_id,path.stem,card['product_name_raw']),session_id,path.stem,m['observed_at'],
                 card['product_name_raw'],category,card['display_price'],original,card['display_price_raw'],
                 semantics,card['sales_raw'],int(card['variant_trigger_visible']),json.dumps(secondary,ensure_ascii=False)))
    return {'observed_products':len(cards),'clipped_card_fragments':len(parsed)-len(cards),
            'all_categories_verified':False,'all_variants_verified':False,'price_badges_verified':False}


def context_remaining_seconds(observed_at, session_at, context_at):
    """Preserve both original 900s limits; reserve time for normal search return."""
    instant=datetime.fromisoformat(observed_at)
    ages=[(instant-datetime.fromisoformat(value)).total_seconds() for value in (session_at,context_at)]
    if any(age<0 for age in ages):raise ValueError('store_context_timestamp_in_future')
    return 900-max(ages)


def collect_store_pages(session_id,*,page_limit=20,output:Path|None=None,category:str|None=None,
                        traverse_categories=False,pages_per_category=4,category_limit=30,preferred_categories=()):
    import os,re,time
    from appium import webdriver
    from appium.options.android import UiAutomator2Options
    from .device_lock import device_lock
    from .device_gate import assert_device_allowed
    from .diagnostics import command
    from .live_address import FoodNativeAddressUI,xpath_literal
    from .location_navigation import NavigationStop
    if not 1<=page_limit<=60:raise ValueError('store_page_limit_requires_1_to_60')
    if category is not None and (not category.strip() or len(category)>50):raise ValueError('invalid_menu_category')
    if category is not None and traverse_categories:raise ValueError('single_category_and_traversal_conflict')
    if not 1<=pages_per_category<=20 or not 1<=category_limit<=60:raise ValueError('invalid_category_traversal_limits')
    cfg=profile();device=os.environ['ANDROID_UDID']
    clocks=rows('''SELECT s.observed_at session_at,c.observed_at context_at FROM flash_store_sessions s
        JOIN flash_shop_discoveries d ON d.id=s.discovery_id JOIN flash_city_contexts c ON c.id=d.city_context_id
        WHERE s.id=?''',(session_id,))
    if len(clocks)!=1:raise ValueError('flash_store_session_required')
    result={'session_id':session_id,'status':'running','pages':0,'evidence_ids':[],
            'observed_product_cards':0,'all_categories_verified':False,'all_variants_verified':False}
    def save():
        if output:
            output.parent.mkdir(parents=True,exist_ok=True);temp=output.with_suffix('.tmp')
            temp.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');temp.replace(output)
    with device_lock(device):
        assert_device_allowed(device)
        version=re.search(r'versionName=(\S+)',command(['adb','-s',device,'shell','dumpsys','package',cfg['package_name']])['output'])
        if not version or version.group(1)!=cfg['app_version']:raise ValueError('unobserved_app_version')
        driver=webdriver.Remote(os.getenv('APPIUM_URL','http://127.0.0.1:4723'),options=UiAutomator2Options().load_capabilities({
            'platformName':'Android','appium:automationName':'UiAutomator2','appium:udid':device,
            'appium:noReset':True,'appium:newCommandTimeout':90}))
        try:
            driver.update_settings({'waitForIdleTimeout':2000,'disableIdLocatorAutocompletion':True})
            ui=FoodNativeAddressUI(driver,device,cfg['app_version'],capture_channel='flash');seen:set[tuple]=set()
            if category is not None or traverse_categories:
                xml,meta=ui.snapshot('flash_liquor_menu_scroll')
                record_store_page(session_id,ui.last_path)
            if category is not None:
                if category not in navigable_sidebar_categories(xml):raise ValueError('requested_category_not_visible')
                scope=sidebar_scope(xml)
                if scope is None:raise ValueError('store_sidebar_not_unique')
                selector='//*[@class="android.widget.ScrollView"][@bounds='+xpath_literal(scope.get('bounds'))+']//*[@text='+xpath_literal(category)+']'
                ui.mutate('xpath',selector,'flash_liquor_menu_category',cfg['activity'])
                result['requested_category']=category
                # AX does not expose which category is selected. Record the
                # navigation request, leaving product category attribution empty.
                result['category_selection_verified']=False
            visits:list[dict[str,Any]]=[];visited:set[str]=set();current_category=None;category_pages=0;sidebar_scrolls=0;sidebar_views=set()
            if traverse_categories:
                result['category_visits']=visits
                result['category_selection_verified']=False
            reason='page_limit'
            for index in range(page_limit):
                reason='page_limit'
                xml,meta=ui.snapshot('flash_liquor_menu_scroll')
                observed_at=meta.get('observed_at') or read_capture(ui.last_path)[1]['observed_at']
                remaining=context_remaining_seconds(observed_at,clocks[0]['session_at'],clocks[0]['context_at'])
                if remaining<120:
                    reason='fresh_context_refresh_required'
                    result.update(refresh_required=True,context_seconds_remaining=remaining,
                                  all_categories_verified=False,all_variants_verified=False)
                    if remaining>0:
                        # Current viewport may have moved after the last recorded page.
                        # Save a still-valid reference for return-to-search, not a stale one.
                        report=record_store_page(session_id,ui.last_path,_locked_continuation=True)
                        result['pages']+=1;result['observed_product_cards']+=report['observed_products']
                        result['evidence_ids'].append(ui.last_path.stem)
                    break
                if traverse_categories and current_category is None:
                    if len(visited)>=category_limit:reason='category_limit';break
                    labels=navigable_sidebar_categories(xml)
                    available=[label for label in labels if label not in visited]
                    while not available:
                        signature=tuple(labels)
                        if not labels or signature in sidebar_views or sidebar_scrolls>=4:break
                        sidebar_views.add(signature);scope=sidebar_scope(xml)
                        if scope is None:raise ValueError('store_sidebar_not_unique')
                        selector='//*[@class="android.widget.ScrollView"][@bounds='+xpath_literal(scope.get('bounds'))+']'
                        containers=driver.find_elements('xpath',selector)
                        if len(containers)!=1:raise ValueError('store_sidebar_not_unique')
                        assert_device_allowed(device);ui.snapshot('flash_liquor_menu_scroll_preflight')
                        rect=containers[0].rect;height=min(rect['height'],menu_visible_bottom(xml)-rect['y'])
                        if height<100:raise ValueError('store_sidebar_occluded')
                        driver.execute_script('mobile: scrollGesture',{'left':int(rect['x']+rect['width']*.1),
                            'top':int(rect['y']+height*.05),'width':int(rect['width']*.8),
                            'height':int(height*.85),'direction':'down','percent':0.7})
                        sidebar_scrolls+=1;time.sleep(4)
                        xml,meta=ui.snapshot('flash_liquor_menu_scroll')
                        if meta['activity']!=cfg['activity']:raise ValueError('store_activity_changed')
                        labels=navigable_sidebar_categories(xml);available=[label for label in labels if label not in visited]
                    if not available:reason='no_new_visible_categories';break
                    available.sort(key=lambda label:0 if any(term in label for term in preferred_categories) else 1)
                    current_category=available[0];scope=sidebar_scope(xml)
                    if scope is None:raise ValueError('store_sidebar_not_unique')
                    selector='//*[@class="android.widget.ScrollView"][@bounds='+xpath_literal(scope.get('bounds'))+']//*[@text='+xpath_literal(current_category)+']'
                    xml,meta=ui.mutate('xpath',selector,'flash_liquor_menu_category',cfg['activity'])
                    visited.add(current_category);category_pages=0;seen=set()
                    visits.append({'requested_category':current_category,'request_evidence_id':ui.last_path.stem,
                                   'pages':0,'end_verified':False,'variants_verified':False})
                report=record_store_page(session_id,ui.last_path,_locked_continuation=index>0 or category is not None or traverse_categories)
                result['pages']+=1;result['observed_product_cards']+=report['observed_products'];result['evidence_ids'].append(ui.last_path.stem);save()
                if traverse_categories:
                    category_pages+=1;visits[-1]['pages']=category_pages
                    with connect() as db:
                        db.execute('UPDATE flash_store_categories SET status=\'partial\',pages_read=pages_read+1 WHERE session_id=? AND category_raw=?',
                                   (session_id,current_category))
                signature=tuple((c['product_name_raw'],c['display_price_raw']) for c in parse_store_cards(xml))
                if not signature or signature in seen:
                    reason='no_supported_menu_cards' if not signature else 'repeated_visible_menu_cards'
                    if traverse_categories:
                        visits[-1]['reason']=reason;current_category=None;save();continue
                    break
                seen.add(signature)
                if traverse_categories and category_pages>=pages_per_category:
                    visits[-1]['reason']='category_page_limit';current_category=None;save();continue
                if index==page_limit-1:break
                if meta['activity']!=cfg['activity']:raise ValueError('store_activity_changed')
                scope=product_menu_scope(xml)
                selector=('//*[@class="androidx.recyclerview.widget.RecyclerView"][@bounds='+xpath_literal(scope.get('bounds'))+']') if scope is not None else None
                containers=driver.find_elements('xpath',selector) if selector else driver.find_elements('class name','androidx.recyclerview.widget.RecyclerView')
                if len(containers)!=1:raise ValueError('store_menu_scroll_scope_not_unique')
                if str(containers[0].get_attribute('scrollable')).lower()!='true':
                    reason='observed_non_scrollable_menu'
                    if traverse_categories:
                        visits[-1]['reason']=reason;current_category=None;save();continue
                    break
                assert_device_allowed(device);ui.snapshot('flash_liquor_menu_scroll_preflight')
                # The list's AX rectangle extends beneath the fixed checkout
                # overlay. Keep the gesture inside its observed visible body.
                rect=containers[0].rect
                driver.execute_script('mobile: scrollGesture',{'left':int(rect['x']+rect['width']*.1),
                    'top':int(rect['y']+rect['height']*.1),'width':int(rect['width']*.8),
                    'height':int(rect['height']*.55),'direction':'down','percent':0.7})
                time.sleep(4)
            result.update(status='partial',reason=reason)
        except NavigationStop as error:result.update(status=error.status,reason=error.reason,auto_retry=False)
        except ValueError as error:result.update(status='needs_review',reason=str(error),auto_retry=False)
        finally:
            driver.quit();save()
            if category is not None and result['pages']:
                with connect() as db:
                    db.execute('UPDATE flash_store_categories SET status=?,pages_read=pages_read+? WHERE session_id=? AND category_raw=?',
                        ('partial',result['pages'],session_id,category))
    return result
