"""Five fresh default-buy records per workbook region; stop globally on gate."""
import argparse,json,os,sys,re
from pathlib import Path
from collections import Counter
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from beer_system.settings import ROOT
from beer_system.region_collection import load_targets
from beer_system.detail_region import DetailRegionRun,atomic_json
from beer_system.detail_region_worker import run_region_details
from beer_system.device_gate import assert_device_allowed
from beer_system.collection_control import assert_collection_enabled
from beer_system.region_samples import export_sample_review

def main():
    if hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(encoding='utf-8')
    p=argparse.ArgumentParser();p.add_argument('--output',required=True);p.add_argument('--execute',action='store_true')
    p.add_argument('--limit',type=int,default=5);args=p.parse_args()
    if args.limit<1:raise ValueError('positive_sample_limit_required')
    if args.execute:assert_collection_enabled()
    directory=Path(args.output).resolve()
    if not directory.is_relative_to((ROOT/'result').resolve()):raise ValueError('result_directory_required')
    directory.mkdir(parents=True,exist_ok=True)
    targets=load_targets(ROOT/'各大区门店分表.xlsx')
    regions=sorted({t['region'] for t in targets if t['region'].endswith('大区')})
    manifest=[]
    for index,region in enumerate(regions,1):
        folder=directory/f'{index:02d}-{region}'
        run=DetailRegionRun(folder) if (folder/'run.json').exists() else DetailRegionRun.create(ROOT/'各大区门店分表.xlsx',folder,region)
        if run.data['source_sha256']!=targets[0]['source_sha256'] or run.data['region']!=region:
            raise ValueError('sample_source_changed')
        run.data.update(sample_limit=args.limit,sample_limit_basis='observed_products',requested_strategy={'entry':'立即购买','checks_required':2},
                        sample_bundle_directory=str(directory),
                        sample_district_limit=1,sample_search_page_limit=3,
                        sample_scope='fresh default products; partial menu; not full region')
        if not run.data.get('active_collection_mode') and not run.data.get('current_target_id'):
            cities=Counter(s['target']['city_code'] for s in run.data['states'])
            run.data['states'].sort(key=lambda s:(not bool(s['target']['city_code']),-cities[s['target']['city_code']],
                not bool(re.search(r'酒行|酒水|酒类|送酒|啤酒|歪马|1919',s['target']['store'])),s['target']['city_code'],s['target']['source_row']))
        run.save();manifest.append({'region':region,'directory':str(folder),'status':run.data['status'],
            'source_rows':run.data['scope']['stores'],'new_complete':run.data.get('direct_verified_products',0),
            'new_observed':run.data.get('observed_item_rows',0),'sample_basis':'observed_products_complete_and_pending_separate'})
    path=directory/'samples.json';atomic_json(path,manifest)
    export_sample_review(directory)
    if args.execute:
        try:assert_device_allowed(os.environ['ANDROID_UDID'])
        except RuntimeError as error:
            for entry in manifest:entry.update(execution_status='blocked_by_device',reason=str(error))
            atomic_json(path,manifest);print(json.dumps({'status':'blocked','reason':str(error),'manifest':str(path)},ensure_ascii=False));return
        for entry in manifest:
            if entry['status']=='sample_complete':continue
            entry.update(status='running',execution_status='running',reason=None)
            atomic_json(path,manifest)
            result=run_region_details(entry['directory'])
            entry.update(status=result['status'],new_complete=result.get('direct_verified_products',0),
                new_observed=result.get('observed_item_rows',0),reason=result.get('reason'),execution_status='stopped')
            atomic_json(path,manifest)
            export_sample_review(directory)
            if result['status'] not in {'sample_complete','complete','pass_finished_with_gaps'}:break
    print(json.dumps({'regions':len(regions),'manifest':str(path),'executed':args.execute},ensure_ascii=False))

if __name__=='__main__':main()
