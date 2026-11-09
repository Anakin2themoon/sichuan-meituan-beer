"""Bounded observed food-menu traversal; no cart/checkout or blind resume."""
import os
import time
import xml.etree.ElementTree as ET
from .device_lock import device_lock
from .device_gate import assert_device_allowed
from .live_address import FoodNativeAddressUI
from .location_navigation import NavigationStop
from .menu_observations import menu_profile, parse_menu_cards, texts
from .native_poi import visible_nodes
from .price_qualification import start_session, qualify_visible_offers, save_session_progress
from .store import rows


def enter_visible_food_shop(ui,shop_id,confirmation_id):
    """Open only an actually visible directory card at a fresh verified address."""
    from .food_live import parse_food_shop_cards
    from datetime import datetime
    import json
    xml,m=ui.snapshot('food_menu_entry_preflight')
    if m['activity']==menu_profile()['menu_activity']:
        return
    if m['activity']!=ui.cfg['home_activity']:
        raise NavigationStop('needs_review','open_verified_food_home_or_target_shop')
    records=rows('''SELECT lc.*,l.label,s.name,e.device_id FROM location_channel_confirmations lc
        JOIN locations l ON l.id=lc.location_id JOIN evidence e ON e.id=lc.evidence_id
        JOIN discoveries d ON d.location_id=lc.location_id JOIN shops s ON s.id=d.shop_id
        WHERE lc.id=? AND lc.channel='food' AND s.id=? AND s.origin='live_ui' AND d.origin='live_ui' ''',
        (confirmation_id,shop_id))
    if not records or records[0]['device_id']!=ui.udid:
        raise NavigationStop('needs_review','shop_discovery_and_device_confirmation_required')
    item=records[0]
    elapsed=(datetime.fromisoformat(m['observed_at'])-datetime.fromisoformat(item['observed_at'])).total_seconds()
    if not 0<=elapsed<=900:
        raise NavigationStop('needs_review','menu_entry_requires_fresh_location_confirmation')
    headers=[n for n in visible_nodes(ET.fromstring(xml)) if n.get('resource-id')==ui.cfg['address_id']]
    if len(headers)!=1 or (headers[0].get('text') or headers[0].get('content-desc') or '').removesuffix(ui.cfg['address_suffix'])!=item['label']:
        raise NavigationStop('needs_review','menu_entry_directory_address_not_read_back')
    if sum(card['name']==item['name'] and card['name_status']=='observed' for card in parse_food_shop_cards(xml,ui.cfg))!=1:
        raise NavigationStop('needs_review','target_full_shop_card_not_visible')
    selector='new UiSelector().text('+json.dumps(item['name'],ensure_ascii=False)+').className("android.widget.TextView")'
    ui.mutate('-android uiautomator',selector,'food_menu_context',ui.cfg['home_activity'])


def visible_categories(xml, cfg=None):
    cfg = cfg or menu_profile()
    root = ET.fromstring(xml)
    suffixes = (cfg['category_selected_suffix'], cfg['category_unselected_suffix'])
    containers = [n for n in visible_nodes(root) if n.get('class',n.tag)=='androidx.recyclerview.widget.RecyclerView'
                  and any((c.get('content-desc') or '').endswith(suffixes) for c in visible_nodes(n))]
    if len(containers) != 1:
        raise NavigationStop('needs_review', 'menu_category_container_not_unique')
    names = []
    for node in visible_nodes(containers[0]):
        name = node.get('text') or ''
        if name and node.get('content-desc') in tuple(name+s for s in suffixes):
            if name in names:
                raise NavigationStop('needs_review', 'duplicate_menu_category_label')
            names.append(name)
    return names


class ObservedFoodMenuEnumerator:
    def __init__(self, ui, shop_id, confirmation_id, page_limit=10, action_limit=30):
        if not 1 <= page_limit <= 50 or not 1 <= action_limit <= 80:
            raise ValueError('menu_budget_out_of_range')
        self.ui, self.cfg = ui, menu_profile()
        self.shop_id, self.confirmation_id = shop_id, confirmation_id
        self.page_limit, self.action_limit = page_limit, action_limit
        self.actions = 0
        self.session = None
        self.progress = {'categories_seen': [], 'category_pages': {}, 'evidence_ids': [],
                         'price_ids': [], 'gaps': [], 'actions': 0}

    def read(self, stage='food_menu_page'):
        xml, metadata = self.ui.snapshot(stage)
        if metadata['package'] != self.cfg['package_name'] or metadata['activity'] != self.cfg['menu_activity']:
            raise NavigationStop('needs_review', 'menu_activity_changed')
        return xml, metadata

    def guard_action(self):
        if getattr(self.ui,'action_guard',None):self.ui.action_guard()
        assert_device_allowed(self.ui.udid)
        self.read()
        if self.actions >= self.action_limit:
            raise NavigationStop('partial', 'menu_action_budget')
        self.actions += 1
        self.progress['actions'] = self.actions

    def scroll(self, selector):
        self.guard_action()
        matches = self.ui.driver.find_elements('xpath', selector)
        if len(matches) != 1 or str(matches[0].get_attribute('scrollable')).lower() != 'true':
            raise NavigationStop('needs_review', 'menu_scroll_container_unverified')
        time.sleep(4)
        result = bool(self.ui.driver.execute_script('mobile: scrollGesture',
                      {'elementId': matches[0].id, 'direction': 'down', 'percent': 0.7}))
        time.sleep(4)
        return result

    def choose(self, name):
        self.guard_action()
        matches = []
        for suffix in (self.cfg['category_selected_suffix'], self.cfg['category_unselected_suffix']):
            matches.extend(self.ui.driver.find_elements('accessibility id', name+suffix))
        if len(matches) != 1:
            raise NavigationStop('needs_review', 'menu_category_locator_not_unique')
        matches[0].click()
        time.sleep(4)
        xml, _ = self.read()
        root = ET.fromstring(xml)
        if sum(n.get('content-desc') == name+self.cfg['category_selected_suffix'] for n in visible_nodes(root)) != 1:
            raise NavigationStop('needs_review', 'category_selection_not_read_back')

    def inspect_beer_variants(self,xml):
        from .variant_selector import NativeFoodVariantAdapter,traverse_visible_variants
        from .live_address import xpath_literal
        for card in parse_menu_cards(xml):
            if card['beer_classification']!='beer' or card['direct_add_offer']:
                continue
            self.guard_action()
            name=xpath_literal(card['name'])
            selector="//*[@class='android.view.ViewGroup' and @clickable='true' and .//*[@text="+name+"] and count(.//*[@content-desc='选规格'])=1]//*[@content-desc='选规格']"
            matches=self.ui.driver.find_elements('xpath',selector)
            if len(matches)!=1:
                self.progress['gaps'].append({'name':card['name'],'reason':'variant_trigger_not_unique_or_unsupported'})
                continue
            matches[0].click();time.sleep(4)
            result=traverse_visible_variants(NativeFoodVariantAdapter(self,card['name']),limit=16)
            self.progress['gaps'].append({'name':card['name'],'reason':result['reason']})
            # Security is read again before closing a normal specification popup.
            self.guard_action();self.ui.driver.back();time.sleep(4);self.read()

    def enumerate(self):
        try:
            xml, _ = self.read('food_menu_context')
            shop = rows("SELECT name FROM shops WHERE id=? AND channel='food' AND origin='live_ui'", (self.shop_id,))
            if not shop:
                raise NavigationStop('needs_review','verified_food_shop_required')
            if shop[0]['name'] not in texts(ET.fromstring(xml),self.cfg):
                # A collapsed header is not identity evidence. Restore once using
                # the observed outer container; still require the exact full name.
                self.guard_action()
                outer = self.ui.driver.find_elements('class name',self.cfg['outer_scroll_class'])
                if len(outer)!=1:
                    raise NavigationStop('needs_review','menu_header_restore_container_not_unique')
                self.ui.driver.execute_script('mobile: scrollGesture',{'elementId':outer[0].id,'direction':'up','percent':1.0})
                time.sleep(4)
                self.read('food_menu_context')
            self.session = start_session(self.ui.last_path, self.shop_id, self.confirmation_id)
            # At expanded header the category lists can be only a few pixels
            # high. Bring the observed outer menu into view before interpreting
            # a container boundary; it is not an empty category catalogue.
            for _ in range(2):
                xml, _ = self.read()
                if visible_categories(xml,self.cfg):
                    break
                self.guard_action()
                outer=self.ui.driver.find_elements('class name',self.cfg['outer_scroll_class'])
                if len(outer)!=1:
                    raise NavigationStop('needs_review','menu_body_container_not_unique')
                self.ui.driver.execute_script('mobile: scrollGesture',{'elementId':outer[0].id,'direction':'down','percent':0.9})
                time.sleep(4)
            xml,_=self.read()
            if not visible_categories(xml,self.cfg):
                raise NavigationStop('needs_review','menu_categories_still_clipped_or_unnamed')
            pages = 0; processed = set(); category_views = set(); reason = 'menu_page_budget'
            while pages < self.page_limit:
                xml, _ = self.read()
                names = visible_categories(xml, self.cfg)
                for name in names:
                    if name not in self.progress['categories_seen']:
                        self.progress['categories_seen'].append(name)
                pending = [name for name in names if name not in processed]
                pending.sort(key=lambda name: not any(word in name for word in ('酒','饮','啤')))
                if not pending:
                    signature = tuple(names)
                    if signature in category_views:
                        reason = 'repeated_category_view'; break
                    category_views.add(signature)
                    more = self.scroll(self.cfg['category_list_xpath'])
                    # Read the final viewport even if the gesture reports end.
                    if not more:
                        final_xml, _ = self.read()
                        if not any(n not in processed for n in visible_categories(final_xml, self.cfg)):
                            reason = 'visible_category_container_end_only'; break
                    continue
                name = pending[0]
                self.choose(name)
                fingerprints = set()
                while pages < self.page_limit:
                    xml, _ = self.read()
                    if sum(n.get('content-desc')==name+self.cfg['category_selected_suffix'] for n in visible_nodes(ET.fromstring(xml)))!=1:
                        self.progress['gaps'].append({'category':name,'reason':'category_changed_during_product_scroll'})
                        break
                    report = qualify_visible_offers(self.session, self.ui.last_path)
                    self.progress['evidence_ids'].append(self.ui.last_path.stem)
                    self.progress['price_ids'].extend(report['price_ids'])
                    self.progress['gaps'].extend(report['gaps'])
                    self.progress['category_pages'][name] = self.progress['category_pages'].get(name, 0)+1
                    pages += 1
                    self.inspect_beer_variants(xml)
                    signature = tuple((c['name'], c['primary_display_raw']) for c in parse_menu_cards(xml))
                    save_session_progress(self.session, self.progress)
                    if not signature:
                        self.progress['gaps'].append({'category': name, 'reason': 'no_supported_offer_cards'})
                        break
                    if signature in fingerprints:
                        self.progress['gaps'].append({'category': name, 'reason': 'repeated_product_view'})
                        break
                    fingerprints.add(signature)
                    if pages >= self.page_limit:
                        break
                    if not self.scroll(self.cfg['product_list_xpath']):
                        # False only proves this container's gesture boundary.
                        self.progress['gaps'].append({'category': name, 'reason': 'product_container_end_unverified'})
                        # Capture final viewport before switching category.
                        final_xml, _ = self.read()
                        if sum(n.get('content-desc')==name+self.cfg['category_selected_suffix'] for n in visible_nodes(ET.fromstring(final_xml)))!=1:
                            self.progress['gaps'].append({'category':name,'reason':'category_changed_at_container_boundary'})
                            break
                        final = qualify_visible_offers(self.session, self.ui.last_path)
                        pages += 1
                        self.progress['category_pages'][name] += 1
                        self.progress['evidence_ids'].append(self.ui.last_path.stem)
                        self.progress['price_ids'].extend(final['price_ids'])
                        self.progress['gaps'].extend(final['gaps'])
                        break
                processed.add(name)
            save_session_progress(self.session, self.progress, reason=reason)
            return self.result('partial', reason)
        except NavigationStop as stop:
            state = stop.status if stop.status in {'blocked','needs_review'} else 'partial'
            if self.session:
                save_session_progress(self.session, self.progress, status=state, reason=stop.reason)
            return self.result(state, stop.reason)
        except ValueError as error:
            if self.session:
                save_session_progress(self.session,self.progress,status='needs_review',reason=str(error))
            return self.result('needs_review',str(error))

    def result(self, status, reason):
        return {'status': status, 'reason': reason, 'session_id': self.session, **self.progress,
                'all_categories_verified': False, 'all_variants_verified': False, 'auto_retry': False}


def run_food_menu(shop_id, confirmation_id, page_limit=10, action_limit=30,*,action_guard=None):
    from appium import webdriver
    from appium.options.android import UiAutomator2Options
    cfg = menu_profile(); udid = os.environ['ANDROID_UDID']
    with device_lock(udid):
        assert_device_allowed(udid)
        opts = UiAutomator2Options().load_capabilities({'platformName':'Android','appium:automationName':'UiAutomator2',
               'appium:udid':udid,'appium:noReset':True,'appium:newCommandTimeout':90})
        driver = webdriver.Remote(os.getenv('APPIUM_URL','http://127.0.0.1:4723'),options=opts)
        try:
            driver.update_settings({'waitForIdleTimeout':2000,'disableIdLocatorAutocompletion':True})
            # Verify installed version independently rather than trusting config.
            from .diagnostics import command
            import re
            version = re.search(r'versionName=(\S+)', command(['adb','-s',udid,'shell','dumpsys','package',cfg['package_name']])['output'])
            if not version or version.group(1) != cfg['app_version']:
                raise ValueError('unobserved_app_version')
            ui = FoodNativeAddressUI(driver, udid, version.group(1),action_guard=action_guard)
            try:
                enter_visible_food_shop(ui,shop_id,confirmation_id)
            except NavigationStop as stop:
                return {'status':stop.status,'reason':stop.reason,'auto_retry':False}
            return ObservedFoodMenuEnumerator(ui, shop_id, confirmation_id, page_limit, action_limit).enumerate()
        finally:
            driver.quit()
