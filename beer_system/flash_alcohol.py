"""Observed flash alcohol feed; city readback is not a delivery/SKU receipt."""
import json
import re
from datetime import datetime
from pathlib import Path
import yaml
import xml.etree.ElementTree as ET
from .settings import ROOT
from .evidence import read_capture,register_capture
from .native_poi import visible_nodes
from .normalizer import money,classify_beer
from .merchant_focus import classify_merchant
from .store import rows,connect,digest,now
from .probe import block_reason
from .price_quality import screen_price,policy as price_policy


def profile():
    return yaml.safe_load((ROOT/'config/selectors/meituan_flash_alcohol_observed.yaml').read_text(encoding='utf-8'))


def field(node,resource):
    matches=[n.get('text') or '' for n in visible_nodes(node) if n.get('resource-id')==resource]
    return matches[0] if len(matches)==1 else None


def parse_flash_cards(xml):
    if block_reason(xml):raise ValueError('blocked_flash_capture')
    cfg=profile();root=ET.fromstring(xml);found=[]
    lists=[n for n in visible_nodes(root) if n.get('resource-id')==cfg['product_list_id']]
    if len(lists)!=1:raise ValueError('flash_product_list_not_unique')
    for card in lists[0]:
        name=field(card,cfg['product_name_id']);store=field(card,cfg['store_name_id'])
        if not name or not store:continue
        raw=field(card,cfg['price_id']);amount=None;secondary=[];semantics='unresolved'
        if raw:
            # The real accessibility label contains literal space/surprise tokens.
            match=re.fullmatch(r'[¥￥]space(\d+(?:\.\d{1,2})?)(?:space(surprise|delivery)space[¥￥](\d+(?:\.\d{1,2})?))?',raw)
            plain=re.fullmatch(r'[¥￥](\d+(?:\.\d{1,2})?)',raw)
            limited=re.fullmatch(r'(第|前|买)space(\d+)space(瓶|罐|听|桶|件)space[¥￥]space(\d+(?:\.\d{1,2})?)(?:/(瓶|罐|听|桶|件))?(?:space(?:(surprise|delivery)space)?[¥￥](\d+(?:\.\d{1,2})?))?',raw)
            if match:
                amount=money(match.group(1));secondary=[match.group(3)] if match.group(3) else []
                semantics=(match.group(2)+'_display_unverified') if match.group(2) else 'display_semantics_unverified'
            elif plain:
                amount=money(plain.group(1));semantics='display_semantics_unverified'
            elif limited:
                amount=money(limited.group(4));secondary=[limited.group(7)] if limited.group(7) else []
                semantics='multi_buy_unit_display' if limited.group(1)=='买' else 'quantity_limited_display'
        original=money(secondary[0]) if len(secondary)==1 else None
        basis='display_and_original_pair' if original is not None else 'original_not_exposed'
        if amount is not None and not secondary and semantics=='display_semantics_unverified':
            original=amount;basis='single_unconditional_display_equal_by_convention'
        exclusive=price_policy()['exclusive_labels']
        conditions=' | '.join(value for n in visible_nodes(card) for value in (n.get('text') or '',n.get('content-desc') or '')
                              if value and any(label in value for label in exclusive))
        quality=screen_price(amount,original,semantics,(raw or '')+' '+conditions,name)
        merchant=classify_merchant(store)
        found.append({'product_name_raw':name,'store_name_raw':store,'display_amount':amount,'display_price_raw':raw,
                      'original_amount':original,'price_mapping_basis':basis,
                      'price_quality':quality,'condition_text':conditions,
                      'secondary_prices':secondary,'price_semantics':semantics,'sales_raw':field(card,cfg['sales_id']),
                      'delivery_raw':field(card,cfg['delivery_id']),'beer_classification':classify_beer(name),
                      'merchant_classification':merchant['classification'],'specialist_candidate':merchant['include_candidate']})
    return found


def checked(path,stage_key,activity):
    xml,m=read_capture(path);cfg=profile()
    if (m['channel']!='flash' or m['package']!=cfg['package_name'] or m['app_version']!=cfg['app_version'] or
        m.get('activity')!=cfg[activity] or m.get('stage') not in cfg[stage_key] or m.get('action_error')):
        raise ValueError('flash_capture_context_unverified')
    return xml,m


def bind_visible_chengdu(main_path:Path,flash_path:Path):
    return bind_visible_city(main_path,flash_path,'510100')


def bind_visible_city(main_path:Path,flash_path:Path,city_code):
    cfg=profile();main,mm=checked(main_path,'main_stages','main_activity');flash,fm=checked(flash_path,'directory_stages','directory_activity')
    city=rows("SELECT name FROM areas WHERE code=? AND parent_code='510000' AND level='city'",(city_code,))
    if not city:raise ValueError('unknown_sichuan_city')
    city_name=city[0]['name'];aliases={city_name,city_name.removesuffix('市')}
    label=field(ET.fromstring(main),cfg['main_address_id']);location=field(ET.fromstring(flash),cfg['flash_address_id'])
    known=rows('''SELECT DISTINCT l.id,d.name district_name,d.code district_code FROM locations l
                 JOIN location_channel_confirmations lc ON lc.location_id=l.id
                 JOIN areas d ON d.code=l.district_code AND d.parent_code=l.city_code
                 WHERE l.label=? AND l.city_code=? AND l.source='live_ui' ''',(location,city_code))
    # Native public-POI confirmation binds this exact location to its city and
    # county. The observed main header uses county names outside central areas.
    if len(known)==1:
        aliases.add(known[0]['district_name'])
        aliases.update(cfg.get('district_header_aliases',{}).get(known[0]['district_code'],[]))
    native_proof=None
    if location and label==location and len(known)==1:
        receipts=rows('''SELECT lc.id,lc.observed_at,e.xml_path FROM location_channel_confirmations lc
            JOIN evidence e ON e.id=lc.evidence_id WHERE lc.location_id=? AND lc.channel='food'
            AND e.source='live_ui' AND e.device_id=? ORDER BY lc.observed_at DESC''',(known[0]['id'],mm['device_id']))
        for receipt in receipts:
            age=(datetime.fromisoformat(mm['observed_at'])-datetime.fromisoformat(receipt['observed_at'])).total_seconds()
            if not 0<=age<=900:continue
            from .evidence import ROOT as evidence_root
            from .food_live import profile as food_profile
            food_cfg=food_profile()
            _,proof=read_capture(evidence_root/receipt['xml_path'])
            if (proof['channel']=='food' and proof['device_id']==mm['device_id'] and proof['package']==cfg['package_name']
                and proof['app_version']==cfg['app_version'] and proof['observed_at']==receipt['observed_at']
                and proof.get('stage')==food_cfg['home_stage'] and proof.get('activity')==food_cfg['home_activity']
                and not proof.get('action_error')):
                native_proof=receipt['id'];break
    if not location or (label not in {name+' · '+location for name in aliases} and native_proof is None):
        raise ValueError('city_full_address_label_chain_required')
    if len(known)!=1:raise ValueError('known_public_location_required_for_city_chain')
    elapsed=(datetime.fromisoformat(fm['observed_at'])-datetime.fromisoformat(mm['observed_at'])).total_seconds()
    if mm['device_id']!=fm['device_id'] or not 0<=elapsed<=900:raise ValueError('flash_city_navigation_window_mismatch')
    key=digest('flash-city-chain',main_path.stem,flash_path.stem)
    with connect() as db:
        register_capture(db,main_path,mm);register_capture(db,flash_path,fm)
        db.execute("INSERT OR IGNORE INTO flash_city_contexts VALUES(?,?,?,?,?,?,?,'visible_city_address_chain',0)",
                   (key,city_code,location,fm['device_id'],main_path.stem,flash_path.stem,fm['observed_at']))
        if native_proof:
            db.execute('INSERT OR IGNORE INTO flash_native_city_proofs VALUES(?,?,?)',
                       (key,native_proof,'native_food_city_main_flash_same_public_point'))
    return {'city_context_id':key,'city_code':city_code,'location_label':location,'delivery_verified':False,
            'region_basis':'visible_city_address_chain',
            'city_proof_basis':'native_food_city_main_flash_same_public_point' if native_proof else 'main_city_and_flash_public_point',
            'native_food_confirmation_id':native_proof}


def record_flash_page(context_id,path:Path,*,_locked_scroll_continuation=False):
    cfg=profile();xml,m=checked(path,'directory_stages','directory_activity')
    context=rows('SELECT * FROM flash_city_contexts WHERE id=?',(context_id,))
    if not context:raise ValueError('flash_city_context_required')
    context=context[0]
    elapsed=(datetime.fromisoformat(m['observed_at'])-datetime.fromisoformat(context['observed_at'])).total_seconds()
    if m['device_id']!=context['device_id'] or not 0<=elapsed<=900:raise ValueError('flash_page_city_window_mismatch')
    header=field(ET.fromstring(xml),cfg['flash_address_id'])
    if (header is not None and header!=context['location_label']) or (header is None and not _locked_scroll_continuation):
        raise ValueError('flash_current_address_mismatch')
    cards=parse_flash_cards(xml)
    with connect() as db:
        register_capture(db,path,m)
        for c in cards:
            observation=digest('flash-alcohol-card',context_id,path.stem,c['product_name_raw'],c['store_name_raw'])
            db.execute('''INSERT INTO flash_alcohol_observations VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(id) DO UPDATE SET display_amount=excluded.display_amount,
               price_semantics=excluded.price_semantics,secondary_prices_json=excluded.secondary_prices_json,
               merchant_classification=excluded.merchant_classification,specialist_candidate=excluded.specialist_candidate''',
               (observation,context_id,path.stem,m['observed_at'],
                c['product_name_raw'],c['store_name_raw'],c['display_amount'],c['display_price_raw'],json.dumps(c['secondary_prices'],ensure_ascii=False),
                c['price_semantics'],c['sales_raw'],c['delivery_raw'],c['beer_classification'],c['merchant_classification'],int(c['specialist_candidate'])))
            db.execute('''INSERT INTO flash_price_pairs VALUES(?,?,?,?,2,?)
                ON CONFLICT(observation_id) DO UPDATE SET price=excluded.price,original_price=excluded.original_price,
                mapping_basis=excluded.mapping_basis,parser_version=excluded.parser_version,updated_at=excluded.updated_at''',
                (observation,c['display_amount'],c['original_amount'],c['price_mapping_basis'],now()))
            db.execute('''INSERT INTO flash_price_quality VALUES(?,?,?,?,?,?) ON CONFLICT(observation_id)
                DO UPDATE SET included=excluded.included,reasons_json=excluded.reasons_json,
                condition_text=excluded.condition_text,rule_version=excluded.rule_version,updated_at=excluded.updated_at''',
                (observation,int(c['price_quality']['include']),json.dumps(c['price_quality']['reasons']),c['condition_text'],c['price_quality']['rule_version'],now()))
    return {'observed_products':len(cards),'specialist_beer_candidates':sum(c['specialist_candidate'] and c['beer_classification']=='beer' for c in cards),
            'qualified_prices_created':0,'delivery_verified':False,'all_variants_verified':False}


def collect_visible_flash(context_id,page_limit=8,*,subcategory='啤酒'):
    """One locked scroll-only run; initial full location readback is mandatory."""
    import os,time,re
    from appium import webdriver
    from appium.options.android import UiAutomator2Options
    from .device_lock import device_lock
    from .device_gate import assert_device_allowed
    from .live_address import FoodNativeAddressUI
    from .diagnostics import command
    from .location_navigation import NavigationStop
    if not 1<=page_limit<=20:raise ValueError('flash_page_limit_requires_1_to_20')
    if subcategory not in ('啤酒',None):raise ValueError('unobserved_subcategory')
    stage='flash_alcohol_beer_scroll' if subcategory else 'flash_alcohol_catalogue_scroll'
    cfg=profile();udid=os.environ['ANDROID_UDID']
    with device_lock(udid):
        assert_device_allowed(udid)
        version=re.search(r'versionName=(\S+)',command(['adb','-s',udid,'shell','dumpsys','package',cfg['package_name']])['output'])
        if not version or version.group(1)!=cfg['app_version']:raise ValueError('unobserved_app_version')
        opts=UiAutomator2Options().load_capabilities({'platformName':'Android','appium:automationName':'UiAutomator2',
             'appium:udid':udid,'appium:noReset':True,'appium:newCommandTimeout':90})
        driver=webdriver.Remote(os.getenv('APPIUM_URL','http://127.0.0.1:4723'),options=opts)
        reports=[];evidence=[];seen=set();reason='page_limit';more=True
        try:
            driver.update_settings({'waitForIdleTimeout':2000,'disableIdLocatorAutocompletion':True})
            ui=FoodNativeAddressUI(driver,udid,version.group(1),capture_channel='flash')
            # Establish current address before the observed beer filter collapses
            # the header. All subsequent actions in this lock are filter/scroll.
            ui.snapshot(stage)
            reports.append(record_flash_page(context_id,ui.last_path));evidence.append(ui.last_path.stem)
            if page_limit==1:
                return {'status':'partial','reason':'page_limit','pages':1,'evidence_ids':evidence,'reports':reports,'full_chengdu_coverage':False}
            assert_device_allowed(udid)
            category_text=cfg['beer_subcategory_text'] if subcategory else cfg['all_subcategory_text']
            selector='new UiSelector().resourceId('+json.dumps(cfg['subcategory_id'])+').text('+json.dumps(category_text,ensure_ascii=False)+')'
            category=driver.find_elements('-android uiautomator',selector)
            if len(category)!=1:raise ValueError('flash_product_filter_not_unique')
            ui.snapshot('flash_alcohol_filter_preflight');category[0].click();time.sleep(4)
            for index in range(page_limit-1):
                xml,m=ui.snapshot(stage)
                report=record_flash_page(context_id,ui.last_path,_locked_scroll_continuation=True)
                reports.append(report);evidence.append(ui.last_path.stem)
                signature=tuple((c['product_name_raw'],c['store_name_raw'],c['display_price_raw']) for c in parse_flash_cards(xml))
                if not signature:reason='no_supported_product_cards';break
                if not more:reason='observed_container_boundary_only';break
                if signature in seen:reason='repeated_visible_products';break
                seen.add(signature)
                if index==page_limit-2:break
                assert_device_allowed(udid)
                if driver.current_activity!=cfg['directory_activity']:raise ValueError('flash_activity_changed')
                elements=driver.find_elements('id',cfg['product_list_id'])
                if len(elements)!=1 or str(elements[0].get_attribute('scrollable')).lower()!='true':
                    raise ValueError('flash_scroll_container_unverified')
                ui.snapshot('flash_alcohol_scroll_preflight')
                time.sleep(4)
                more=bool(driver.execute_script('mobile: scrollGesture',{'elementId':elements[0].id,'direction':'down','percent':0.7}))
                time.sleep(4)
            return {'status':'partial','reason':reason,'pages':len(reports),'evidence_ids':evidence,'reports':reports,
                    'qualified_prices_created':0,'full_chengdu_coverage':False}
        except NavigationStop as stop:
            return {'status':stop.status,'reason':stop.reason,'pages':len(reports),'evidence_ids':evidence,'auto_retry':False}
        except ValueError as error:
            return {'status':'needs_review','reason':str(error),'pages':len(reports),'evidence_ids':evidence,'auto_retry':False}
        finally:driver.quit()
