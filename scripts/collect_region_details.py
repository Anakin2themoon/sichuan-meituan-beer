"""Complete-detail region entry; --execute is required for device operations."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from beer_system.settings import ROOT
from beer_system.detail_region import DetailRegionRun,atomic_json
from beer_system.detail_region_worker import run_region_details


def main():
    if hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(encoding='utf-8')
    parser=argparse.ArgumentParser()
    parser.add_argument('--workbook',default=str(ROOT/'各大区门店分表.xlsx'))
    parser.add_argument('--region',default='成都大区')
    parser.add_argument('--output')
    parser.add_argument('--resume',action='store_true')
    parser.add_argument('--execute',action='store_true')
    parser.add_argument('--strategy',choices=['direct-buy-default'],default='direct-buy-default')
    args=parser.parse_args()
    if args.resume:
        if not args.output:parser.error('--resume requires --output')
        run=DetailRegionRun(args.output)
        from beer_system.region_collection import load_targets
        current_hash=load_targets(args.workbook)[0]['source_sha256']
        if run.data['region']!=args.region or run.data['source_sha256']!=current_hash:
            raise ValueError('resume_source_or_region_changed')
    else:
        output=Path(args.output) if args.output else ROOT/'result'/('region-details-'+datetime.now().strftime('%Y%m%d-%H%M%S'))
        run=DetailRegionRun.create(args.workbook,output,args.region)
    run.data['requested_strategy']={'entry':'立即购买','variant_policy':'leave_default_unchanged',
        'checks_required':2,'submit_order':False,'payment':False,'duplicate_policy':'one_current_record_per_source_store_product'}
    run.save()
    atomic_json(ROOT/'data/current_detail_region.json',{'directory':str(run.directory),'workflow':run.data['workflow']})
    result=run_region_details(run.directory) if args.execute else run.data
    print(json.dumps({'directory':str(run.directory),'status':result['status'],
        'source_stores':result['scope']['stores'],'completed_stores':result.get('completed_stores',0),
        'complete_item_quotes':result.get('complete_item_quotes',0),'reason':result.get('reason'),
        'direct_verified_products':result.get('direct_verified_products',0),
        'direct_pending_products':result.get('direct_pending_products',0),
        'auto_running':result.get('auto_running',False)},ensure_ascii=False,indent=2))


if __name__=='__main__':main()
