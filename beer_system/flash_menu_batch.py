"""Consume visible specialist-shop discoveries through normal menu navigation.

This is a bounded portion of the menu backlog, never a merchant census.
"""
import json
import os
import re
import time
from datetime import datetime,timezone
from pathlib import Path
from typing import Any
from .device_gate import assert_device_allowed
from .device_lock import device_lock
from .diagnostics import command
from .evidence import read_capture
from .flash_shops import SEARCH_ACTIVITY,parse_shop_results,record_shop_results,open_visible_specialist,restore_specialist_search_view
from .flash_store_menu import checked_menu,collect_store_pages,sidebar_categories
from .retail_observations import parse_retail_cards,profile
from .settings import ROOT
from .store import rows
from .merchant_focus import merchant_scope_allows,merchant_priority,beer_scope_policy


def return_store_to_search(session_id,evidence_id,context_id,query):
    from appium import webdriver
    from appium.options.android import UiAutomator2Options
    from .live_address import FoodNativeAddressUI
    path=ROOT/'data'/'captures'/(evidence_id+'.xml')
    reference,rm=checked_menu(path,{'flash_liquor_menu_scroll','flash_liquor_menu_category','flash_liquor_store_entry'})
    sessions=rows('''SELECT s.entry_evidence_id FROM flash_store_sessions s
        JOIN flash_shop_discoveries d ON d.id=s.discovery_id WHERE s.id=? AND d.city_context_id=?''',(session_id,context_id))
    if len(sessions)!=1:raise ValueError('menu_return_session_context_mismatch')
    belongs=(sessions[0]['entry_evidence_id']==evidence_id or bool(rows(
        'SELECT 1 FROM flash_store_products WHERE session_id=? AND evidence_id=? LIMIT 1',(session_id,evidence_id))))
    if not belongs:raise ValueError('menu_return_evidence_not_in_session')
    age=(datetime.now(timezone.utc)-datetime.fromisoformat(rm['observed_at'])).total_seconds()
    if not 0<=age<=900:raise ValueError('menu_return_reference_not_fresh')
    cfg=profile();device=os.environ['ANDROID_UDID']
    if rm['device_id']!=device:raise ValueError('menu_return_wrong_device')
    with device_lock(device):
        assert_device_allowed(device)
        version=re.search(r'versionName=(\S+)',command(['adb','-s',device,'shell','dumpsys','package',cfg['package_name']])['output'])
        if not version or version.group(1)!=cfg['app_version']:raise ValueError('unobserved_app_version')
        driver=webdriver.Remote(os.getenv('APPIUM_URL','http://127.0.0.1:4723'),options=UiAutomator2Options().load_capabilities({
            'platformName':'Android','appium:automationName':'UiAutomator2','appium:udid':device,
            'appium:noReset':True,'appium:newCommandTimeout':90}))
        try:
            driver.update_settings({'waitForIdleTimeout':2000,'disableIdLocatorAutocompletion':True})
            ui=FoodNativeAddressUI(driver,device,cfg['app_version'],capture_channel='flash')
            xml,m=ui.snapshot('flash_liquor_store_return_preflight')
            def signature(value):return tuple((c['product_name_raw'],c['display_price_raw']) for c in parse_retail_cards(value))
            if (m['activity']!=cfg['activity'] or not signature(reference) or signature(xml)!=signature(reference)
                or sidebar_categories(xml)!=sidebar_categories(reference)):
                raise ValueError('menu_return_view_changed')
            assert_device_allowed(device);driver.back();time.sleep(4)
            _,m=ui.snapshot('flash_liquor_store_returned_search')
            if m['activity']!=SEARCH_ACTIVITY:raise ValueError('menu_return_search_not_visible')
            record_shop_results(context_id,ui.last_path,query)
            return {'status':'search_restored','evidence_id':ui.last_path.stem}
        finally:driver.quit()


def collect_visible_shop_menus(context_id,search_report,*,shop_limit=1,page_limit=30,output:Path|None=None,merchant_scope='specialist',target_store_name=None):
    if not 1<=shop_limit<=3 or not 1<=page_limit<=60:raise ValueError('invalid_visible_menu_batch_limits')
    if search_report.get('city_context_id')!=context_id or not search_report.get('evidence_ids'):
        raise ValueError('menu_batch_search_report_required')
    query=search_report['query'];path=ROOT/'data'/'captures'/(search_report['evidence_ids'][-1]+'.xml')
    record_shop_results(context_id,path,query)
    xml,_=read_capture(path)
    candidates=list({c['shop_name_raw']:c for c in parse_shop_results(xml) if merchant_scope_allows(c['shop_name_raw'],merchant_scope)}.values())
    from .coverage_plan import normalized
    def target_candidates(cards):
        return [c for c in cards if target_store_name is None or normalized(c['shop_name_raw'])==normalized(target_store_name)]
    candidates=target_candidates(candidates)
    restoration=None
    if not candidates:
        restore_kwargs={'merchant_scope':merchant_scope} if merchant_scope!='specialist' else {}
        if target_store_name is not None:restore_kwargs['target_store_name']=target_store_name
        restoration=restore_specialist_search_view(context_id,query,scroll_limit=min(20,max(1,len(search_report['evidence_ids']))),**restore_kwargs)
        if restoration['status']=='specialist_visible':
            xml,_=read_capture(ROOT/'data'/'captures'/(restoration['evidence_id']+'.xml'))
            candidates=target_candidates(list({c['shop_name_raw']:c for c in parse_shop_results(xml)
                if merchant_scope_allows(c['shop_name_raw'],merchant_scope)}.values()))
    context=rows('SELECT * FROM flash_city_contexts WHERE id=?',(context_id,))[0]
    prior=rows('''SELECT d.shop_name_raw,count(DISTINCT s.id) visits FROM flash_shop_discoveries d
        JOIN flash_city_contexts c ON c.id=d.city_context_id LEFT JOIN flash_store_sessions s ON s.discovery_id=d.id
        WHERE c.city_code=? AND c.location_label=? GROUP BY d.shop_name_raw''',(context['city_code'],context['location_label']))
    counts={r['shop_name_raw']:r['visits'] for r in prior}
    candidates.sort(key=lambda c:(merchant_priority(c['shop_name_raw'])[0],counts.get(c['shop_name_raw'],0)))
    result:dict[str,Any]={'status':'running','steps':[],'city_context_id':context_id,'all_shops_verified':False,
                         'all_store_products_verified':False,'all_variants_verified':False,'auto_retry':False,'merchant_scope':merchant_scope}
    if restoration:result['search_restoration']=restoration
    def save():
        if output:
            output.parent.mkdir(parents=True,exist_ok=True);temporary=output.with_suffix('.tmp')
            temporary.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');temporary.replace(output)
    save()
    for card in candidates[:shop_limit]:
        step={'store':card['shop_name_raw'],'status':'running','stage':'store_entry'};result['steps'].append(step);save()
        try:
            entry_kwargs={'merchant_scope':merchant_scope} if merchant_scope!='specialist' else {}
            entry=open_visible_specialist(context_id,card['shop_name_raw'],query,**entry_kwargs);step['entry']=entry;save()
            step['stage']='menu_categories';save()
            menu_output=output.with_name(output.stem+'-'+entry['session_id']+'.menu.json') if output else None
            if menu_output:step['menu_progress_file']=str(menu_output);save()
            menu=collect_store_pages(entry['session_id'],page_limit=page_limit,traverse_categories=True,
                                     pages_per_category=3,category_limit=30,output=menu_output,
                                     preferred_categories=beer_scope_policy()['preferred_menu_categories'] if merchant_scope=='beer_all_merchants' else ())
            step['menu']=menu;step['status']=menu['status'];save()
            if menu['status']!='partial':
                result.update(status=menu['status'],reason=menu.get('reason','menu_requires_review'));break
            step['stage']='return_to_search';save()
            reference=menu['evidence_ids'][-1] if menu['evidence_ids'] else entry['entry_evidence_id']
            step['return']=return_store_to_search(entry['session_id'],reference,context_id,query)
            step['status']='partial';save()
            if menu.get('refresh_required'):
                result.update(status='partial',reason='fresh_context_refresh_required',
                    pending_menu_candidates=[c['shop_name_raw'] for c in candidates
                        if c['shop_name_raw'] not in {s['store'] for s in result['steps']}],
                    fresh_address_required=True)
                break
        except Exception as error:
            try:assert_device_allowed(os.environ['ANDROID_UDID']);status='needs_review'
            except RuntimeError:status='blocked'
            step.update(status=status,reason=getattr(error,'reason',str(error) if isinstance(error,ValueError) else type(error).__name__))
            result.update(status=status,reason=step['reason']);break
    if result['status']=='running':result['status']='partial'
    if not candidates:result['reason']='no_visible_specialist_candidates'
    save();return result
