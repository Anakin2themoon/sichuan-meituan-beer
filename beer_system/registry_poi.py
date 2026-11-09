"""Find supplied merchant names in the normal city-wide public POI picker.

POI matches are address candidates, not verified Meituan merchant identities.
"""
import argparse
import json
import os
import time
import xml.etree.ElementTree as ET
from pathlib import Path

from .coverage_plan import normalized
from .device_gate import assert_device_allowed
from .device_lock import device_lock
from .food_live import profile
from .live_address import FoodNativeAddressUI
from .location_navigation import NavigationStop
from .native_flash import open_public_service
from .native_poi import visible_nodes
from .evidence import read_capture, register_capture
from .registry_run import read_csv, write_csv
from .store import now, connect


def classify_poi_matches(target, candidates):
    matches = [c for c in candidates if c.city_code == target['city_code'] and c.district_code
               and c.address and normalized(c.label) == target['name_match_key']]
    unique = {(c.city_code,c.district_code,c.label,c.address):c for c in matches}
    if len(unique)==1:
        return 'exact_public_poi_candidate_not_store_verified', list(unique.values())
    if unique:
        return 'ambiguous_public_poi_candidates', list(unique.values())
    return 'no_exact_match_in_visible_public_pois', []


def run_lookup(directory, *, first_city=None, target_limit=None):
    from appium import webdriver
    from appium.options.android import UiAutomator2Options
    directory=Path(directory)
    targets=read_csv(directory/'plan/store_targets.csv')
    seen_path=directory/'本批次发现门店.csv'
    seen={(r['city_code'],normalized(r['store'])) for r in read_csv(seen_path)} if seen_path.exists() else set()
    if first_city:
        targets.sort(key=lambda t:(t['city_code']!=first_city,t['city_code']=='510100',t['city_code'],
                                   (t['city_code'],t['name_match_key']) not in seen,int(t['source_row'])))
    state_path=directory/'registry-poi-progress.json'
    progress=json.loads(state_path.read_text(encoding='utf-8')) if state_path.exists() else {
        'started_at':now(),'results':{},'address_candidates':[],'all_merchants_verified':False,'all_skus_verified':False}
    progress.update(status='running',auto_running=True,auto_retry=False,updated_at=now())
    progress.pop('reason',None);progress.pop('finished_at',None)
    fields=['target_id','source_store_id','city_code','city_name','source_store_name','status',
            'query','fetched_at','evidence_id','visible_candidate_count','exact_candidate_count','reason']
    candidate_fields=['target_id','source_store_id','source_store_name','poi_label','poi_address',
                      'poi_city_code','poi_district_code','exact_name_candidate','evidence_id','fetched_at']

    def save():
        records=[]
        for target in targets:
            records.append({**{k:target.get(k,'') for k in fields},'status':'not_queried',
                            **progress['results'].get(target['target_id'],{})})
        write_csv(directory/'本批次门店地址检索.csv',records,fields)
        write_csv(directory/'本批次门店地址候选.csv',progress['address_candidates'],candidate_fields)
        progress['attempted_targets']=len(progress['results'])
        progress['queried_targets']=sum(r['status'] in {'exact_public_poi_candidate_not_store_verified',
            'ambiguous_public_poi_candidates','no_exact_match_in_visible_public_pois'} for r in progress['results'].values())
        progress['total_targets']=len(targets)
        progress['updated_at']=now()
        temp=state_path.with_suffix('.tmp');temp.write_text(json.dumps(progress,ensure_ascii=False,indent=2),encoding='utf-8');temp.replace(state_path)
        main_path=directory/'run.json'
        main=json.loads(main_path.read_text(encoding='utf-8'))
        main.update(status=progress['status'] if progress['status'] in {'running','blocked','needs_review'} else 'partial',
                    auto_running=progress['auto_running'],phase='registry_poi_lookup',
                    address_lookup_progress_file=str(state_path.resolve()),address_targets_queried=progress['queried_targets'])
        if progress.get('reason'):main['reason']=progress['reason']
        elif main['status']=='running':main.pop('reason',None)
        if progress['auto_running']:main.pop('finished_at',None)
        for path in (main_path,directory.parents[1]/'current_registry_run.json'):
            temp=path.with_suffix('.tmp');temp.write_text(json.dumps(main,ensure_ascii=False,indent=2),encoding='utf-8');temp.replace(path)

    save()
    cfg=profile();device=os.environ['ANDROID_UDID'];executed=0
    try:
        # This entry checks the current page and persistent gate before navigation.
        open_public_service('food')
        with device_lock(device):
            assert_device_allowed(device)
            driver=webdriver.Remote(os.getenv('APPIUM_URL','http://127.0.0.1:4723'),options=UiAutomator2Options().load_capabilities({
                'platformName':'Android','appium:automationName':'UiAutomator2','appium:udid':device,
                'appium:autoLaunch':False,'appium:noReset':True,'appium:newCommandTimeout':90}))
            try:
                driver.update_settings({'waitForIdleTimeout':2000,'disableIdLocatorAutocompletion':True})
                for target in targets:
                    prior=progress['results'].get(target['target_id'],{})
                    if prior.get('status') in {'exact_public_poi_candidate_not_store_verified','ambiguous_public_poi_candidates','no_exact_match_in_visible_public_pois','input_review'}:
                        continue
                    if target_limit is not None and executed>=target_limit:
                        progress.update(status='partial',reason='explicit_target_budget');break
                    started=time.monotonic();assert_device_allowed(device)
                    item={k:target.get(k,'') for k in fields};item.update(status='querying',query=target['source_store_name'])
                    progress['results'][target['target_id']]=item
                    progress['current_target_id']=target['target_id'];save()
                    ui=FoodNativeAddressUI(driver,device,cfg['app_version'],capture_channel='food')
                    try:
                        query=target['source_store_name']
                        if not target['city_code'] or not 1<=len(query)<=80 or any(ord(c)<32 for c in query):
                            item.update(status='input_review',reason='invalid_city_or_public_name_query');continue
                        ui.open_picker();screen=ui.capture()
                        if screen.city_code!=target['city_code']:
                            ui.select_city(target['city_code'],target['city_name']);screen=ui.capture()
                        if screen.city_code!=target['city_code']:
                            raise NavigationStop('needs_review','registry_poi_city_not_confirmed')
                        ui.search(query);screen=ui.capture()
                        if screen.city_code!=target['city_code']:
                            raise NavigationStop('needs_review','registry_poi_city_changed_during_search')
                        inputs=[n.get('text') or '' for n in visible_nodes(ET.fromstring(screen.xml))
                                if n.get('class')==cfg['input_class']]
                        if len(inputs)!=1 or normalized(inputs[0])!=normalized(query):
                            raise NavigationStop('needs_review','registry_full_name_query_not_read_back')
                        status,matches=classify_poi_matches(target,screen.candidates)
                        if not ui.poi_path:raise ValueError('registry_food_poi_capture_required')
                        _,metadata=read_capture(ui.poi_path)
                        with connect() as db:register_capture(db,ui.poi_path,metadata)
                        item.update(status=status,evidence_id=screen.evidence_id,fetched_at=now(),
                                    visible_candidate_count=len(screen.candidates),exact_candidate_count=len(matches),
                                    reason='visible_public_poi_results_only_not_exhaustive_or_store_identity_proof')
                        matched={c.key for c in matches}
                        for c in screen.candidates:
                            progress['address_candidates'].append({'target_id':target['target_id'],'source_store_id':target['source_store_id'],
                                'source_store_name':target['source_store_name'],'poi_label':c.label,'poi_address':c.address,
                                'poi_city_code':c.city_code,'poi_district_code':c.district_code,
                                'exact_name_candidate':c.key in matched,'evidence_id':screen.evidence_id,'fetched_at':item['fetched_at']})
                    except Exception as error:
                        try:assert_device_allowed(device);status='needs_review'
                        except RuntimeError:status='blocked'
                        item.update(status=status,reason=getattr(error,'reason',str(error)),fetched_at=now(),
                                    evidence_id=ui.last_path.stem if ui.last_path else '')
                        progress.update(status=status,reason=item['reason']);break
                    finally:
                        executed+=1;save()
                    # Real UI snapshots already take time; bound repeated querying.
                    remaining=15-(time.monotonic()-started)
                    if remaining>0:time.sleep(min(15,remaining))
                else:
                    progress.update(status='address_pass_finished_with_unresolved_store_identities')
            finally:driver.quit()
    except Exception as error:
        try:assert_device_allowed(device);status='needs_review'
        except RuntimeError:status='blocked'
        progress.update(status=status,reason=getattr(error,'reason',str(error)))
    finally:
        progress.update(auto_running=False,finished_at=now());save()
    return progress


def main():
    parser=argparse.ArgumentParser(description='User registry public POI lookup; no GPS or private endpoints')
    parser.add_argument('--run-directory',type=Path,required=True)
    parser.add_argument('--first-city')
    parser.add_argument('--target-limit',type=int)
    args=parser.parse_args()
    if args.target_limit is not None and args.target_limit<1:parser.error('--target-limit must be positive')
    result=run_lookup(args.run_directory,first_city=args.first_city,target_limit=args.target_limit)
    print(json.dumps({k:result[k] for k in ('status','reason','queried_targets','total_targets') if k in result},ensure_ascii=False,indent=2))


if __name__=='__main__':main()
