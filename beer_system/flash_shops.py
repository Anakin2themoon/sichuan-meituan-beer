"""Observed normal flash merchant-search results, with explicit address readback."""
from .device_session import connect_device
import json
import re
from datetime import datetime
from pathlib import Path
import xml.etree.ElementTree as ET
from .evidence import read_capture,register_capture
from .native_poi import visible_nodes
from .merchant_focus import classify_merchant,merchant_scope_allows
from .flash_alcohol import profile,field
from .probe import block_reason
from .store import rows,connect,digest

SEARCH_ACTIVITY='com.sankuai.waimai.store.search.ui.GlobalSearchActivity'
RESULT_LIST='com.sankuai.meituan:id/ci8'
QUERY_ID='com.sankuai.meituan:id/kko'
LOCATION_ID='com.sankuai.meituan:id/search_location_address'


def bind_search_navigation(context_id,origin_path,search_path,query,*,_locked_navigation=False):
    """Anchor a shortened search header to a full address before normal search.

    Only the live, exclusively held directory -> search transition calls this.
    A matching prefix alone cannot establish a collection location.
    """
    if not _locked_navigation:raise ValueError('locked_search_navigation_required')
    origin,om=read_capture(origin_path);search,sm=read_capture(search_path);cfg=profile()
    found=rows('SELECT * FROM flash_city_contexts WHERE id=?',(context_id,))
    if len(found)!=1:raise ValueError('shop_search_city_context_required')
    c=found[0];displayed=field(ET.fromstring(search),LOCATION_ID)
    for meta in (om,sm):
        age=(datetime.fromisoformat(meta['observed_at'])-datetime.fromisoformat(c['observed_at'])).total_seconds()
        if (meta['channel']!='flash' or meta['package']!=cfg['package_name'] or meta['app_version']!=cfg['app_version']
            or meta['device_id']!=c['device_id'] or not 0<=age<=900 or meta.get('action_error')):
            raise ValueError('search_navigation_context_mismatch')
    if (om['activity']!=cfg['directory_activity'] or om.get('stage') not in ('flash_shop_search_origin','flash_shop_search_top_restored')
        or sm['activity']!=SEARCH_ACTIVITY or sm.get('stage')!='flash_liquor_search_results_loaded'
        or field(ET.fromstring(origin),cfg['flash_address_id'])!=c['location_label']
        or field(ET.fromstring(search),QUERY_ID)!=query
        or not 0<=(datetime.fromisoformat(sm['observed_at'])-datetime.fromisoformat(om['observed_at'])).total_seconds()<=900):
        raise ValueError('search_navigation_address_chain_mismatch')
    if not displayed or (displayed!=c['location_label'] and (len(displayed)<4 or not c['location_label'].startswith(displayed))):
        raise ValueError('search_navigation_displayed_address_mismatch')
    with connect() as db:
        register_capture(db,origin_path,om);register_capture(db,search_path,sm)
        db.execute('INSERT OR IGNORE INTO flash_search_navigation_proofs VALUES(?,?,?,?,?,?)',
                   (context_id,query,origin_path.stem,search_path.stem,displayed,sm['observed_at']))
    return {'address_basis':'full_origin_and_search_navigation','displayed_location':displayed,
            'search_header_truncated':displayed!=c['location_label']}


def parse_shop_results(xml):
    if block_reason(xml):raise ValueError('blocked_shop_search')
    root=ET.fromstring(xml)
    lists=[n for n in visible_nodes(root) if n.get('resource-id')==RESULT_LIST]
    if len(lists)!=1:raise ValueError('shop_result_list_not_unique')
    found=[]
    for card in lists[0]:
        texts=[n.get('text').strip() for n in visible_nodes(card) if n.get('text') and n.get('text').strip()]
        # Observed 2026-11-08 merchant layout: a rating precedes monthly sales;
        # use the named storefront control, not the previous arbitrary text.
        names=[n.get('text','').strip() for n in visible_nodes(card)
               if n.get('resource-id')=='com.sankuai.meituan:id/v5w' and n.get('text','').strip()]
        if len(names)==1 and sum(t.startswith('起送') for t in texts)==1 and sum(t.startswith('月售') for t in texts)==1:
            focus=classify_merchant(names[0])
            found.append({'shop_name_raw':names[0],
                'shop_sales_raw':next(t for t in texts if t.startswith('月售')),
                'minimum_order_raw':next(t for t in texts if t.startswith('起送')),
                'delivery_raw':' | '.join(t for t in texts if '配送' in t or '分钟' in t),
                'merchant_classification':focus['classification'],'specialist_candidate':focus['include_candidate'],
                'result_type':'named_merchant_card','raw_texts':texts})
            continue
        # Observed beer product cards place the storefront immediately before
        # the minimum-order row. Monthly sales above it belong to the product.
        minimum=[i for i,t in enumerate(texts) if t.startswith('起送')]
        monthly=[i for i,t in enumerate(texts) if t.startswith('月售')]
        if len(minimum)==1 and minimum[0]>0:
            candidate=texts[minimum[0]-1]
            product_layout=(any(t.startswith(('酒精度:','麦汁浓度:','保质期:')) for t in texts)
                            or bool(monthly and monthly[0]<minimum[0]-1))
            if product_layout:
                if (candidate.startswith(('¥','￥','月售','起送','酒精度','麦汁浓度','保质期'))
                    or re.fullmatch(r'[\d.\s+]+|\d+分钟',candidate)
                    or not any('配送' in t for t in texts[minimum[0]+1:])):continue
                focus=classify_merchant(candidate)
                found.append({'shop_name_raw':candidate,'shop_sales_raw':None,
                    'product_sales_raw':texts[monthly[0]] if len(monthly)==1 else None,
                    'minimum_order_raw':texts[minimum[0]],
                    'delivery_raw':' | '.join(t for t in texts if '配送' in t or '分钟' in t),
                    'merchant_classification':focus['classification'],'specialist_candidate':focus['include_candidate'],
                    'result_type':'product_card_storefront','raw_texts':texts})
                continue
        if len(monthly)!=1 or monthly[0]==0:continue
        index=monthly[0];name_index=index-1
        while name_index>=0 and re.fullmatch(r'\d{1,2}:\d{2}\s*(?:后配送|打烊)',texts[name_index]):name_index-=1
        if name_index<0:continue
        name=texts[name_index]
        if (not name or name in ('去领取','领取') or name.startswith(('¥','￥','月售','起送')) or
            re.fullmatch(r'[\d.\s+]+',name) or not any(t.startswith('起送') for t in texts[index+1:])):continue
        focus=classify_merchant(name)
        found.append({'shop_name_raw':name,'shop_sales_raw':texts[index],
            'minimum_order_raw':next((t for t in texts if t.startswith('起送')),None),
            'delivery_raw':' | '.join(t for t in texts if '配送' in t or '分钟' in t),
            'merchant_classification':focus['classification'],'specialist_candidate':focus['include_candidate'],
            'raw_texts':texts})
    return found


def shop_page_signature(xml):
    # Beer result pages can show different products from the same storefront.
    # Merchant names alone are not evidence of a repeated result page.
    return tuple((c['shop_name_raw'],tuple(c['raw_texts'])) for c in parse_shop_results(xml))


def record_shop_results(context_id,path:Path,query):
    xml,m=read_capture(path);cfg=profile()
    if (m['channel']!='flash' or m['package']!=cfg['package_name'] or m['app_version']!=cfg['app_version'] or
        m['activity']!=SEARCH_ACTIVITY or m.get('stage') not in ('flash_liquor_search_results_loaded','flash_liquor_store_entry_preflight','flash_liquor_shop_search_scroll','flash_liquor_store_returned_search') or m.get('action_error')):
        raise ValueError('shop_search_context_unverified')
    context=rows('SELECT * FROM flash_city_contexts WHERE id=?',(context_id,))
    if len(context)!=1:raise ValueError('shop_search_city_context_required')
    c=context[0];elapsed=(datetime.fromisoformat(m['observed_at'])-datetime.fromisoformat(c['observed_at'])).total_seconds()
    if m['device_id']!=c['device_id'] or not 0<=elapsed<=900:raise ValueError('shop_search_city_window_mismatch')
    root=ET.fromstring(xml)
    displayed=field(root,LOCATION_ID)
    anchored=rows('''SELECT observed_at FROM flash_search_navigation_proofs
        WHERE context_id=? AND query=? AND displayed_location=?''',(context_id,query,displayed)) if displayed!=c['location_label'] else []
    matching_anchor=any(0<=(datetime.fromisoformat(m['observed_at'])-datetime.fromisoformat(a['observed_at'])).total_seconds()<=900 for a in anchored)
    if (displayed!=c['location_label'] and not matching_anchor) or field(root,QUERY_ID)!=query:
        raise ValueError('shop_search_location_or_query_mismatch')
    cards=parse_shop_results(xml)
    with connect() as db:
        register_capture(db,path,m)
        for card in cards:
            db.execute('''INSERT INTO flash_shop_discoveries VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET merchant_classification=excluded.merchant_classification,
                specialist_candidate=excluded.specialist_candidate''',
                (digest('flash-shop',context_id,path.stem,card['shop_name_raw']),context_id,path.stem,m['observed_at'],
                 card['shop_name_raw'],card['shop_sales_raw'],card['delivery_raw'],card['minimum_order_raw'],
                 card['merchant_classification'],int(card['specialist_candidate']),query,json.dumps(card['raw_texts'],ensure_ascii=False)))
    return {'observed_shop_cards':len(cards),'specialist_candidates':sum(bool(c['specialist_candidate']) for c in cards),
            'all_shops_verified':False,'platform_shop_ids_exposed':False}


def open_visible_specialist(context_id,shop_name,query='酒行',*,merchant_scope='specialist'):
    """Open one exact branch already present in the current search viewport."""
    import os,time
    from appium import webdriver
    from appium.options.android import UiAutomator2Options
    from .device_lock import device_lock
    from .device_gate import assert_device_allowed
    from .live_address import FoodNativeAddressUI,xpath_literal
    from .flash_store_menu import bind_store_entry,record_store_page
    from .retail_observations import parse_retail_header,profile as menu_profile
    from .diagnostics import command
    device=os.environ['ANDROID_UDID'];cfg=profile()
    if not merchant_scope_allows(shop_name,merchant_scope):raise ValueError('specialist_shop_required')
    with device_lock(device):
        assert_device_allowed(device)
        version=re.search(r'versionName=(\S+)',command(['adb','-s',device,'shell','dumpsys','package',cfg['package_name']])['output'])
        if not version or version.group(1)!=cfg['app_version']:raise ValueError('unobserved_app_version')
        driver=connect_device(os.getenv('APPIUM_URL','http://127.0.0.1:4723'),options=UiAutomator2Options().load_capabilities({
            'platformName':'Android','appium:automationName':'UiAutomator2','appium:udid':device,
            'appium:noReset':True,'appium:newCommandTimeout':90}))
        try:
            driver.update_settings({'waitForIdleTimeout':2000,'disableIdLocatorAutocompletion':True})
            ui=FoodNativeAddressUI(driver,device,cfg['app_version'],capture_channel='flash')
            xml,meta=ui.snapshot('flash_liquor_store_entry_preflight')
            record_shop_results(context_id,ui.last_path,query)
            matches=[c for c in parse_shop_results(xml) if c['shop_name_raw']==shop_name and merchant_scope_allows(c['shop_name_raw'],merchant_scope)]
            if len(matches)!=1:raise ValueError('visible_specialist_branch_not_unique')
            discovery_id=digest('flash-shop',context_id,ui.last_path.stem,shop_name)
            selector='//*[@resource-id='+xpath_literal(RESULT_LIST)+']//*[@text='+xpath_literal(shop_name)+']'
            xml,meta=ui.mutate('xpath',selector,'flash_liquor_store_entry',SEARCH_ACTIVITY)
            for attempt in range(5):
                if meta['activity']==menu_profile()['activity']:
                    try:header=parse_retail_header(xml)
                    except ValueError:header=None
                    if header is not None:
                        if header['shop_name_raw']!=shop_name:raise ValueError('store_entry_full_name_mismatch')
                        session=bind_store_entry(discovery_id,ui.last_path,merchant_scope=merchant_scope)
                        initial=record_store_page(session['session_id'],ui.last_path)
                        return {**session,'initial_page':initial,'entry_evidence_id':ui.last_path.stem}
                if attempt==4:raise ValueError('store_entry_header_not_ready')
                time.sleep(2);xml,meta=ui.snapshot('flash_liquor_store_entry')
        finally:driver.quit()


def restore_specialist_search_view(context_id,query,*,scroll_limit=10,merchant_scope='specialist',target_store_name=None):
    """Scroll upward from a search footer; validate location/query on every page."""
    import os,time
    from appium import webdriver
    from appium.options.android import UiAutomator2Options
    from .device_lock import device_lock
    from .device_gate import assert_device_allowed
    from .live_address import FoodNativeAddressUI
    from .diagnostics import command
    if not 1<=scroll_limit<=20:raise ValueError('invalid_search_restore_limit')
    device=os.environ['ANDROID_UDID'];cfg=profile()
    with device_lock(device):
        assert_device_allowed(device)
        version=re.search(r'versionName=(\S+)',command(['adb','-s',device,'shell','dumpsys','package',cfg['package_name']])['output'])
        if not version or version.group(1)!=cfg['app_version']:raise ValueError('unobserved_app_version')
        driver=connect_device(os.getenv('APPIUM_URL','http://127.0.0.1:4723'),options=UiAutomator2Options().load_capabilities({
            'platformName':'Android','appium:automationName':'UiAutomator2','appium:udid':device,
            'appium:autoLaunch':False,'appium:noReset':True,'appium:newCommandTimeout':90}))
        try:
            driver.update_settings({'waitForIdleTimeout':2000,'disableIdLocatorAutocompletion':True})
            ui=FoodNativeAddressUI(driver,device,cfg['app_version'],capture_channel='flash');seen=set();top_used=False
            for index in range(scroll_limit+1):
                xml,m=ui.snapshot('flash_liquor_shop_search_scroll')
                record_shop_results(context_id,ui.last_path,query)
                cards=parse_shop_results(xml)
                from .coverage_plan import normalized
                if any(merchant_scope_allows(c['shop_name_raw'],merchant_scope)
                       and (target_store_name is None or normalized(c['shop_name_raw']) == normalized(target_store_name))
                       for c in cards):
                    return {'status':'specialist_visible','evidence_id':ui.last_path.stem,'scrolls':index}
                signature=tuple(c['shop_name_raw'] for c in cards)
                if signature and signature in seen:break
                seen.add(signature)
                if index==scroll_limit:break
                # Observed ordinary search-page "back to top" control. Only
                # use it after query/location/context validation above, once.
                top=driver.find_elements('id','com.sankuai.meituan:id/to_top_img_poiList')
                if not top_used and len(top)==1:
                    top_used=True
                    ui.mutate('id','com.sankuai.meituan:id/to_top_img_poiList',
                              'flash_liquor_shop_search_scroll',SEARCH_ACTIVITY)
                    continue
                containers=driver.find_elements('id',RESULT_LIST)
                if len(containers)!=1:raise ValueError('shop_search_scroll_scope_not_unique')
                assert_device_allowed(device);ui.snapshot('flash_shop_search_scroll_preflight')
                driver.execute_script('mobile: scrollGesture',{'elementId':containers[0].id,'direction':'up','percent':0.7})
                time.sleep(4)
            return {'status':'no_visible_specialist','evidence_id':ui.last_path.stem,'scrolls':index}
        finally:driver.quit()


def wait_search_header(ui,xml,metadata):
    """Pause mutations up to one minute for an overlay; never accept mismatch."""
    import time
    deadline=time.monotonic()+60
    while True:
        if metadata['activity']!=SEARCH_ACTIVITY:raise ValueError('shop_search_activity_changed')
        root=ET.fromstring(xml)
        if field(root,LOCATION_ID) and field(root,QUERY_ID):return xml,metadata
        remaining=deadline-time.monotonic()
        if remaining<=0:raise ValueError('shop_search_header_occluded_after_wait')
        time.sleep(min(5,remaining))
        xml,metadata=ui.snapshot('flash_liquor_shop_search_scroll')


def collect_shop_search(context_id,query='酒行',*,page_limit=10,output:Path|None=None,target_store_name=None):
    import os,re,time
    from appium import webdriver
    from appium.options.android import UiAutomator2Options
    from .device_lock import device_lock
    from .device_gate import assert_device_allowed
    from .diagnostics import command
    from .live_address import FoodNativeAddressUI
    from .location_navigation import NavigationStop
    if not isinstance(query,str) or not 1<=len(query)<=80 or any(ord(c)<32 for c in query):raise ValueError('invalid_shop_query')
    if not 1<=page_limit<=20:raise ValueError('shop_search_page_limit_requires_1_to_20')
    cfg=profile();device=os.environ['ANDROID_UDID'];found=rows('SELECT * FROM flash_city_contexts WHERE id=?',(context_id,))
    if len(found)!=1:raise ValueError('shop_search_city_context_required')
    context=found[0]
    result={'city_context_id':context_id,'query':query,'status':'running','pages':0,
            'evidence_ids':[],'observed_shop_cards':0,'all_shops_verified':False}
    def save():
        if output:
            output.parent.mkdir(parents=True,exist_ok=True);temp=output.with_suffix('.tmp')
            temp.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');temp.replace(output)
    with device_lock(device):
        assert_device_allowed(device)
        version=re.search(r'versionName=(\S+)',command(['adb','-s',device,'shell','dumpsys','package',cfg['package_name']])['output'])
        if not version or version.group(1)!=cfg['app_version']:raise ValueError('unobserved_app_version')
        driver=connect_device(os.getenv('APPIUM_URL','http://127.0.0.1:4723'),options=UiAutomator2Options().load_capabilities({
            'platformName':'Android','appium:automationName':'UiAutomator2','appium:udid':device,'appium:noReset':True,'appium:newCommandTimeout':90}))
        try:
            driver.update_settings({'waitForIdleTimeout':2000,'disableIdLocatorAutocompletion':True})
            ui=FoodNativeAddressUI(driver,device,cfg['app_version'],capture_channel='flash')
            xml,m=ui.snapshot('flash_shop_search_origin')
            elapsed=(datetime.fromisoformat(m['observed_at'])-datetime.fromisoformat(context['observed_at'])).total_seconds()
            if m['activity']!=cfg['directory_activity'] or context['device_id']!=device or not 0<=elapsed<=900:
                raise ValueError('shop_search_origin_context_mismatch')
            if not field(ET.fromstring(xml),cfg['flash_address_id']):
                arrows=driver.find_elements('id','com.sankuai.meituan:id/arrow_iv')
                if len(arrows)!=1:raise ValueError('shop_search_address_header_not_visible')
                xml,m=ui.mutate('id','com.sankuai.meituan:id/arrow_iv','flash_shop_search_top_restored',cfg['directory_activity'])
            if field(ET.fromstring(xml),cfg['flash_address_id'])!=context['location_label']:
                raise ValueError('shop_search_origin_address_mismatch')
            origin_path=ui.last_path
            guide='com.sankuai.waimai.store.search.ui.searchguide.SGSearchGuideActivity'
            ui.mutate('id','com.sankuai.meituan:id/mlw','flash_liquor_search_open',cfg['directory_activity'])
            ui.mutate('id','com.sankuai.meituan:id/search_edit_text','flash_liquor_search_query',guide,text=query)
            ui.mutate('id','com.sankuai.meituan:id/search_button','flash_liquor_search_results_loaded',guide)
            for attempt in range(4):
                xml,m=ui.snapshot('flash_liquor_search_results_loaded')
                root=ET.fromstring(xml);displayed=field(root,LOCATION_ID)
                if (any(n.get('resource-id')==RESULT_LIST for n in visible_nodes(root)) and field(root,QUERY_ID)==query
                    and displayed and (displayed==context['location_label'] or
                        (len(displayed)>=4 and context['location_label'].startswith(displayed)))):break
                if attempt==3:raise ValueError('shop_search_results_not_loaded')
                time.sleep(2)
            result['address_navigation']=bind_search_navigation(context_id,origin_path,ui.last_path,query,_locked_navigation=True)
            seen=set();reason='page_limit'
            for index in range(page_limit):
                xml,m=ui.snapshot('flash_liquor_shop_search_scroll')
                xml,m=wait_search_header(ui,xml,m)
                report=record_shop_results(context_id,ui.last_path,query)
                result['pages']+=1;result['observed_shop_cards']+=report['observed_shop_cards'];result['evidence_ids'].append(ui.last_path.stem);save()
                if target_store_name is not None:
                    from .coverage_plan import normalized
                    if any(normalized(card['shop_name_raw'])==normalized(target_store_name) for card in parse_shop_results(xml)):
                        reason='exact_target_store_visible';result['target_store_visible']=True;break
                signature=shop_page_signature(xml)
                if not signature:reason='no_supported_shop_cards';break
                if signature in seen:reason='repeated_visible_shop_cards';break
                seen.add(signature)
                if index==page_limit-1:break
                assert_device_allowed(device)
                if driver.current_activity!=SEARCH_ACTIVITY:raise ValueError('shop_search_activity_changed')
                containers=driver.find_elements('id',RESULT_LIST)
                if len(containers)!=1:raise ValueError('shop_search_scroll_scope_not_unique')
                ui.snapshot('flash_shop_search_scroll_preflight')
                driver.execute_script('mobile: scrollGesture',{'elementId':containers[0].id,'direction':'down','percent':0.7});time.sleep(4)
            result.update(status='partial',reason=reason)
        except NavigationStop as error:result.update(status=error.status,reason=error.reason,auto_retry=False)
        except ValueError as error:result.update(status='needs_review',reason=str(error),auto_retry=False)
        finally:driver.quit();save()
    return result
