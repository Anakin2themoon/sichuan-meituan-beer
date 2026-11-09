"""Bounded food-channel native address adapter derived from local UI samples.

It starts on the normal food home/address screen, uses no GPS or hidden routes,
and fails for unobserved layouts or ambiguous labels. It is not a flash adapter.
"""
from .device_session import connect_device
import hashlib
import json
import os
import re
import time
from uuid import uuid4
import xml.etree.ElementTree as ET
from .device_gate import assert_device_allowed,mark_blocked
from .collection_control import assert_collection_enabled
from .device_lock import device_lock
from .diagnostics import command
from .food_live import profile,node_texts,parse_food_shop_cards,food_channel_visible
from .location_navigation import AddressScreen,NavigationStop
from .native_poi import visible_nodes,parse_native_candidates,normalize_public_address
from .probe import block_reason
from .settings import ROOT
from .store import rows,now
from .ui_actions import fill_unique_edit_text


def xpath_literal(value):
    if '"' not in value:return '"'+value+'"'
    if "'" not in value:return "'"+value+"'"
    return "concat("+", '\"', ".join('"'+part+'"' for part in value.split('"'))+")"


def alphabetical_city_scope(root):
    """Observed second city screen; exclude the saved-address WebView below it."""
    nodes=list(visible_nodes(root))
    if not any((n.get('text') or '').startswith('当前定位城市') for n in nodes):return None
    matches=[]
    for node in nodes:
        if node.get('class')!='android.view.View' or node.get('scrollable')!='true':continue
        city_rows=[c for c in node if c.get('resource-id') and any(
            n.get('class')=='android.widget.TextView' and n.get('text')==c.get('resource-id') for n in visible_nodes(c))]
        if len(city_rows)>=2:matches.append(node)
    return matches[0] if len(matches)==1 else None


def public_search_scope(root,cfg):
    """Choose the search overlay; saved-address underlays can be displayed=true."""
    parents={c:p for p in root.iter() for c in p}
    anchors=[n for n in visible_nodes(root) if n.get("class",n.tag)==cfg["input_class"]]
    if len(anchors)>1:return None
    focused=bool(anchors)
    if not anchors:
        anchors=[n for n in visible_nodes(root) if n.get("resource-id")==cfg["address_input_id"]]
    city_labels={alias for a in rows("SELECT name FROM areas WHERE level='city'")
                 for alias in (a['name'],a['name'].removesuffix('市'))}|set(cfg['observed_city_aliases'])
    scopes={}
    for anchor in anchors:
        node=anchor;scope=None
        while node is not None:
            if cfg["saved_address_marker"] in node_texts(node):break
            scope=node
            node=parents.get(node)
        if scope is not None and (focused or any(n.get('text') in city_labels and n.get('class',n.tag)==cfg['city_class'] for n in visible_nodes(scope))):
            scopes[id(scope)]=scope
    return next(iter(scopes.values())) if len(scopes)==1 else None


def public_city_entry_selector(root,cfg,city_label):
    basic='//*[@class='+xpath_literal(cfg['city_class'])+'][@text='+xpath_literal(city_label)+']'
    scope=public_search_scope(root,cfg)
    if scope is None or not scope.get('class') or not scope.get('bounds'):
        # Existing single-city layouts still pass the live uniqueness guard.
        return basic
    matches=[n for n in visible_nodes(scope) if n.get('class',n.tag)==cfg['city_class'] and n.get('text')==city_label]
    if len(matches)!=1:raise NavigationStop('needs_review','public_city_entry_not_unique_in_active_search')
    has_edit=any(n.get('class',n.tag)==cfg['input_class'] for n in visible_nodes(scope))
    anchor=('@class='+xpath_literal(cfg['input_class']) if has_edit else '@resource-id='+xpath_literal(cfg['address_input_id']))
    return ('//*[@class='+xpath_literal(scope.get('class'))+'][@bounds='+xpath_literal(scope.get('bounds'))
            +'][.//*['+anchor+']]'+basic)


class FoodNativeAddressUI:
    def __init__(self,driver,udid,app_version,max_actions=60,action_guard=None,capture_channel='food'):
        if not 1<=max_actions<=80:raise ValueError("invalid_native_action_limit")
        self.driver,self.udid,self.version=driver,udid,app_version
        self.cfg=profile();self.actions=0;self.max_actions=max_actions
        self.stage="food_address_initial";self.last_path=None;self.poi_path=None;self.home_path=None
        self.chosen=None;self.candidates={};self.city_label=None
        self.city_list_open=False
        self.action_guard=action_guard
        if capture_channel not in {'food','flash'}:raise ValueError('invalid_capture_channel')
        self.capture_channel=capture_channel
        self.cities={a["name"]:a["code"] for a in rows("SELECT code,name FROM areas WHERE level='city'")}
        self.cities.update({name.removesuffix('市'):code for name,code in list(self.cities.items())})
        self.cities.update(self.cfg["observed_city_aliases"])
        self.districts=rows("""SELECT a.code district_code,a.name district_name,c.code city_code,c.name city_name
                               FROM areas a JOIN areas c ON c.code=a.parent_code WHERE a.level='district'""")
        if app_version!=self.cfg["app_version"]:raise NavigationStop("needs_review","unobserved_app_version")

    def snapshot(self,stage,action_error=None):
        started=time.monotonic()
        xml=self.driver.page_source;reason=block_reason(xml)
        source_done=time.monotonic()
        path=ROOT/"data"/"captures"/(uuid4().hex+".xml");path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes(xml.encode())
        if not self.driver.save_screenshot(str(path.with_suffix(".png"))):raise RuntimeError("capture_screenshot_failed")
        screenshot_done=time.monotonic()
        metadata={"source":"live_ui","channel":self.capture_channel,"channel_verified":False,"stage":stage,"observed_at":now(),
                  "device_id":self.udid,"package":self.driver.current_package,"activity":self.driver.current_activity,
                  "app_version":self.version,"blocked":bool(reason),"reason":reason,"action_error":action_error,
                  "sha256":hashlib.sha256(xml.encode()).hexdigest(),
                  "screenshot_sha256":hashlib.sha256(path.with_suffix(".png").read_bytes()).hexdigest()}
        metadata['timings_ms']={'page_source':round((source_done-started)*1000,2),
            'xml_write_and_screenshot':round((screenshot_done-source_done)*1000,2),
            'capture_to_metadata':round((time.monotonic()-started)*1000,2)}
        path.with_suffix(".json").write_text(json.dumps(metadata,ensure_ascii=False,indent=2),encoding="utf-8")
        self.last_path=path
        from .device_session import observe_device_screen
        observe_device_screen(self.driver,metadata)
        if reason:
            mark_blocked(self.udid,reason,path.stem);raise NavigationStop("blocked",reason)
        if metadata["package"]!=self.cfg["package_name"]:raise NavigationStop("needs_review","unexpected_package")
        return xml,metadata

    def mutate(self,by,value,stage,activity,*,text=None):
        assert_collection_enabled()
        assert_device_allowed(self.udid)
        _,before=self.snapshot(stage+"_before")
        if before["activity"]!=activity:raise NavigationStop("needs_review","unexpected_activity")
        if self.actions>=self.max_actions:raise NavigationStop("partial","native_action_limit")
        if self.action_guard:self.action_guard()
        elements=self.driver.find_elements(by,value)
        if len(elements)!=1:raise NavigationStop("needs_review","native_locator_not_unique:"+str(len(elements)))
        self.actions+=1
        try:
            if text is None:elements[0].click()
            else:fill_unique_edit_text(self.driver,elements[0],text)
        except Exception as ex:
            # Clearing an input can reveal a validation page before typing.
            # Capture and persist its stop instead of losing that evidence.
            known={"input_is_not_observed_edit_text","input_after_clear_is_ambiguous","blocked_after_input_clear"}
            error=str(ex) if isinstance(ex,RuntimeError) and str(ex) in known else type(ex).__name__
            self.snapshot(stage+"_action_error",error)
            raise NavigationStop("needs_review","native_action_failed:"+error) from ex
        time.sleep(4)
        self.stage=stage
        return self.snapshot(stage)

    def capture(self):
        xml,m=self.snapshot(self.stage);root=ET.fromstring(xml)
        self.city_list_open=m["activity"]==self.cfg["poi_activity"] and (self.cfg["city_section_marker"] in node_texts(root) or alphabetical_city_scope(root) is not None)
        scope=public_search_scope(root,self.cfg) if m["activity"]==self.cfg["poi_activity"] and not self.city_list_open else None
        city=None;candidates=[];label=None;deliverable=None;empty_results=False
        if scope is not None:
            labels={n.get("text") for n in visible_nodes(scope) if n.get("class",n.tag)==self.cfg["city_class"]
                    and n.get("text") in self.cities}
            if len(labels)==1:
                self.city_label=labels.pop();city=self.cities[self.city_label]
                layout={"row_class":self.cfg["poi_row_class"],"text_class":self.cfg["poi_row_class"]}
                candidates=parse_native_candidates(ET.tostring(scope,encoding="unicode"),self.districts,layout)
                edits=[n for n in visible_nodes(scope) if n.get('class',n.tag)==self.cfg['input_class']]
                empty_results=(self.stage=='food_public_poi_results' and len(edits)==1
                    and bool(getattr(self,'last_public_query',None)) and edits[0].get('text')==self.last_public_query
                    and '暂无结果，请稍后重试' in node_texts(scope))
                if empty_results:candidates=[]
                self.candidates={c.key:c for c in candidates}
                if self.stage=="food_public_poi_results":self.poi_path=self.last_path
        if m["activity"]==self.cfg["home_activity"]:
            headers=[n for n in visible_nodes(root) if n.get("resource-id")==self.cfg["address_id"]]
            if len(headers)==1:
                label=(headers[0].get("text") or headers[0].get("content-desc") or "").removesuffix(self.cfg["address_suffix"])
            channel_icon=food_channel_visible(root,self.cfg)
            deliverable=channel_icon and any(c["delivery_raw"] and "配送" in c["delivery_raw"] for c in parse_food_shop_cards(xml,self.cfg))
            if self.chosen and label==self.chosen.label:
                city=self.chosen.city_code
                self.home_path=self.last_path
        return AddressScreen(xml,source="live_ui",evidence_id=self.last_path.stem,city_code=city,
                             district_code=self.chosen.district_code if self.chosen and label==self.chosen.label else None,
                             channel="food" if deliverable else None,selected_label=label,deliverable=deliverable,candidates=candidates,
                             empty_search_results=empty_results)

    def open_picker(self):
        xml,m=self.snapshot("food_address_open_initial");root=ET.fromstring(xml)
        if m['activity']==self.cfg['home_activity'] and {'外卖大额神券','全部收下'}<=set(node_texts(root)):
            selector='//*[@class="android.widget.FrameLayout"][@clickable="true"][@bounds='+xpath_literal(self.cfg['coupon_close_bounds'])+']'
            xml,m=self.mutate('xpath',selector,'food_coupon_overlay_closed',self.cfg['home_activity']);root=ET.fromstring(xml)
        if m["activity"]==self.cfg["poi_activity"] and (self.cfg["city_section_marker"] in node_texts(root) or alphabetical_city_scope(root) is not None):
            self.city_list_open=True;self.stage="food_native_city_list"
            return
        if m["activity"]==self.cfg["home_activity"]:
            cancel=[n for n in visible_nodes(root) if n.get("resource-id")==self.cfg["saved_address_cancel_id"] and n.get("text")=="取消"]
            if cancel:
                xml,m=self.mutate("id",self.cfg["saved_address_cancel_id"],"food_saved_address_cancelled",self.cfg["home_activity"])
            if m["activity"]==self.cfg["home_activity"]:
                # The observed header TextView is not clickable; use its
                # unique clickable parent rather than an accessibility action
                # on the label, then require the normal picker readback.
                selector='//*[@clickable="true"][./*[@resource-id='+xpath_literal(self.cfg['address_id'])+']]'
                xml,m=self.mutate("xpath",selector,"food_native_address_picker",self.cfg["home_activity"])
        if m["activity"]!=self.cfg["poi_activity"]:raise NavigationStop("needs_review","native_picker_not_visible")
        # The observed MSC skeleton can outlive the normal click delay. Wait
        # read-only for actual controls; never click a guessed loading region.
        deadline=time.monotonic()+60
        while True:
            root=ET.fromstring(xml)
            placeholder=any(n.get('resource-id')==self.cfg['address_input_id']
                            and n.get('text')==self.cfg['address_placeholder'] for n in visible_nodes(root))
            if public_search_scope(root,self.cfg) is not None or placeholder:break
            remaining=deadline-time.monotonic()
            if remaining<=0:raise NavigationStop('needs_review','native_picker_controls_load_timeout')
            time.sleep(min(5,remaining));xml,m=self.snapshot('food_native_picker_controls_wait')
            if m['activity']!=self.cfg['poi_activity']:raise NavigationStop('needs_review','native_picker_changed_while_loading')
        if public_search_scope(ET.fromstring(xml),self.cfg) is None:
            selector='//*[@resource-id='+xpath_literal(self.cfg["address_input_id"])+'][@text='+xpath_literal(self.cfg["address_placeholder"])+']'
            self.mutate("xpath",selector,"food_native_search_focused",self.cfg["poi_activity"])

    def select_city(self,city_code,city_name):
        if self.cities.get(city_name)!=city_code or (not self.city_label and not self.city_list_open):
            raise NavigationStop("needs_review","city_code_or_scope_unverified")
        if not self.city_list_open:
            xml,_=self.snapshot('food_native_city_entry_scope')
            selector=public_city_entry_selector(ET.fromstring(xml),self.cfg,self.city_label)
            self.mutate("xpath",selector,"food_native_city_list",self.cfg["poi_activity"])
        # The current sample repeats Chengdu in recent and popular cities.
        # Restrict to the observed popular-city section instead of taking first.
        selector='//*[@text='+xpath_literal(self.cfg["city_section_marker"])+']/following-sibling::*[@class='+xpath_literal(self.cfg["city_class"])+'][@text='+xpath_literal(city_name)+']'
        if len(self.driver.find_elements('xpath',selector))==1:
            self.mutate("xpath",selector,"food_native_city_selected",self.cfg["poi_activity"])
        else:
            letters=json.loads((ROOT/'config/sichuan_city_letters.json').read_text(encoding='utf-8'))
            letter=letters.get(city_code)
            if not letter:raise NavigationStop('needs_review','city_letter_not_configured')
            xml,_=self.snapshot('food_native_city_index_preflight')
            alpha=alphabetical_city_scope(ET.fromstring(xml))
            index=('//*[@class="android.view.View"][@text='+xpath_literal(letter)+']' if alpha is not None else
                   '//*[@text="字母索引"]/following-sibling::*[@class="android.view.View"][@text='+xpath_literal(letter)+']')
            self.mutate('xpath',index,'food_native_city_letter',self.cfg['poi_activity'])
            if self.cfg.get('city_dom_scroll_enabled'):
                from .city_dom_scroll import try_scroll_city
                xml,_=self.snapshot('food_native_city_dom_scroll_preflight')
                if alphabetical_city_scope(ET.fromstring(xml)) is not None and self.actions<self.max_actions:
                    if try_scroll_city(self.udid,self.cfg['package_name'],city_name):
                        self.actions+=1;self.snapshot('food_native_city_dom_scrolled')
            # Full alphabetical rows have TextView labels, unlike the repeated
            # recent/popular View chips. Never select the first ambiguous hit.
            row='//*[@resource-id='+xpath_literal(city_name)+']//*[@class="android.widget.TextView"][@text='+xpath_literal(city_name)+']'
            for attempt in range(46):
                if len(self.driver.find_elements('xpath',row))==1:
                    self.mutate('xpath',row,'food_native_city_selected',self.cfg['poi_activity']);break
                if attempt==45:raise NavigationStop('needs_review','city_not_in_bounded_alphabetical_view')
                assert_device_allowed(self.udid)
                xml,meta=self.snapshot('food_native_city_scroll_preflight')
                if meta['activity']!=self.cfg['poi_activity']:raise NavigationStop('needs_review','unexpected_activity')
                scope=alphabetical_city_scope(ET.fromstring(xml))
                if scope is None:raise NavigationStop('needs_review','city_scroll_scope_not_unique')
                containers=self.driver.find_elements('xpath','//*[@class="android.view.View"][@scrollable="true"][@bounds='+xpath_literal(scope.get('bounds') or '')+']')
                if len(containers)!=1:raise NavigationStop('needs_review','city_scroll_scope_not_unique')
                if self.actions>=self.max_actions:raise NavigationStop('partial','native_action_limit')
                if self.action_guard:self.action_guard()
                self.actions+=1
                self.driver.execute_script('mobile: scrollGesture',{'elementId':containers[0].id,'direction':'down','percent':0.65})
                time.sleep(4);self.snapshot('food_native_city_scrolled')
        self.city_list_open=False

    def search(self,query):
        xml,_=self.snapshot("food_native_search_preflight");root=ET.fromstring(xml)
        scope=public_search_scope(root,self.cfg)
        if scope is None or self.city_label not in node_texts(scope):
            raise NavigationStop("needs_review","public_city_scope_required_before_input")
        edits=[n for n in visible_nodes(root) if n.get("class",n.tag)==self.cfg["input_class"]]
        if not edits:
            if not self.city_label:raise NavigationStop("needs_review","city_scope_required_to_focus_input")
            selector='//*[@class='+xpath_literal(self.cfg["city_class"])+'][@text='+xpath_literal(self.city_label)+']/parent::*//*[@resource-id='+xpath_literal(self.cfg["address_input_id"])+']'
            self.mutate("xpath",selector,"food_native_input_refocused",self.cfg["poi_activity"])
        self.mutate("class name",self.cfg["input_class"],"food_public_poi_results",self.cfg["poi_activity"],text=query)
        self.last_public_query=query

    def choose(self,candidate_key):
        candidate=self.candidates.get(candidate_key)
        if not candidate:raise NavigationStop("needs_review","candidate_not_in_observed_pool")
        label=xpath_literal(candidate.label);address=xpath_literal(candidate.address);cls=xpath_literal(self.cfg["poi_row_class"])
        selector='//*[@class='+cls+'][@text='+label+']/parent::*[.//*[@text='+address+']]//*[@class='+cls+'][@text='+label+']'
        self.mutate("xpath",selector,self.cfg["home_stage"],self.cfg["poi_activity"])
        self.chosen=candidate


def run_food_address(target,*,action_guard=None):
    """One reviewed-layout pilot; never starts a province-wide loop or jobs."""
    if target.channel!="food":raise ValueError("food_adapter_does_not_support_flash")
    from appium import webdriver
    from appium.options.android import UiAutomator2Options
    from .location_navigation import NativeLocationNavigator
    from .food_live import confirm_food_location,register_food_directory
    from .store import add_location
    udid=os.environ["ANDROID_UDID"];cfg=profile()
    with device_lock(udid):
        assert_device_allowed(udid)
        version=command(["adb","-s",udid,"shell","dumpsys","package",cfg["package_name"]])["output"]
        matched=re.search(r"versionName=(\S+)",version)
        if not matched or matched.group(1)!=cfg["app_version"]:raise ValueError("unobserved_app_version")
        opts=UiAutomator2Options().load_capabilities({"platformName":"Android","appium:automationName":"UiAutomator2",
             "appium:udid":udid,"appium:noReset":True,"appium:newCommandTimeout":90})
        driver=connect_device(os.getenv("APPIUM_URL","http://127.0.0.1:4723"),options=opts)
        try:
            driver.update_settings({"waitForIdleTimeout":2000,"disableIdLocatorAutocompletion":True})
            ui=FoodNativeAddressUI(driver,udid,matched.group(1),action_guard=action_guard)
            result=NativeLocationNavigator(ui).select(target)
            candidate=result.pop("candidate",None)
            if candidate:result["candidate"]=candidate.__dict__
            if result["status"]=="address_confirmed":
                location=add_location(candidate.label,city_code=candidate.city_code,district_code=candidate.district_code,
                                      address=normalize_public_address(candidate.address),origin="live_ui",status="ui_selected_delivery_unverified")
                targets=rows("SELECT id FROM sampling_targets WHERE city_code=? AND district_code=? AND slot='commercial'",
                             (target.city_code,target.district_code))
                if not targets or not ui.home_path or not ui.poi_path:raise ValueError("confirmation_chain_missing")
                try:
                    receipt=confirm_food_location(ui.home_path,ui.poi_path,location,targets[0]["id"])
                except ValueError as ex:
                    result.update(status="needs_review",live_verified=False,reason=str(ex))
                else:
                    result["confirmation"]=receipt
                    result["directory"]=register_food_directory(ui.home_path,receipt["confirmation_id"])
            result.update(actions=ui.actions,last_evidence_id=ui.last_path.stem if ui.last_path else None,auto_queued=False)
            return result
        finally:
            driver.quit()
