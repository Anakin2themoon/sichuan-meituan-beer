"""Sequential city execution with immutable CSV checkpoints and global stops."""
import json
from pathlib import Path
from uuid import uuid4
from typing import Any
from .city_collection import city_plan,collect_city
from .liquor_catalogue import export_liquor_catalogue


def collect_liquor_province(output:Path,*,execute=False,city_codes=None,page_limit=20,include_covered=False,
                            menu_shop_limit=1,menu_page_limit=30,native_service_chain=True):
    plan=city_plan()['cities'];known={c['code'] for c in plan}
    requested=list(city_codes) if city_codes is not None else [c['code'] for c in plan]
    if not requested or len(set(requested))!=len(requested) or not set(requested)<=known:
        raise ValueError('unique_sichuan_cities_required')
    if not 1<=page_limit<=20:raise ValueError('page_limit_requires_1_to_20')
    if not 0<=menu_shop_limit<=3 or not 1<=menu_page_limit<=60:raise ValueError('invalid_province_menu_limits')
    if not execute:return {'execute':False,'cities':requested,'product_scope':'all','coverage_complete':False,
                           'menu_shop_limit':menu_shop_limit,'menu_page_limit':menu_page_limit,'native_service_chain':native_service_chain}
    if output.exists() and (not output.is_dir() or any(output.iterdir())):raise ValueError('province_run_directory_must_be_empty')
    output.mkdir(parents=True,exist_ok=True)
    progress:dict[str,Any]={'run_id':uuid4().hex,'status':'running','auto_running':True,'cities':requested,
              'steps':[],'coverage_complete':False,'auto_retry':False,'product_scope':'all',
              'menu_shop_limit':menu_shop_limit,'menu_page_limit':menu_page_limit,'native_service_chain':native_service_chain}
    def save():
        temp=output/'progress.tmp';temp.write_text(json.dumps(progress,ensure_ascii=False,indent=2),encoding='utf-8')
        temp.replace(output/'progress.json')
    save();failures=0
    try:
        for code in requested:
            step={'city_code':code,'status':'running'};progress['steps'].append(step);save()
            result=collect_city(code,limit=20,page_limit=page_limit,include_covered=include_covered,
                execute=True,product_scope='all',output=output/(code+'.json'),
                menu_shop_limit=menu_shop_limit,menu_page_limit=menu_page_limit,native_service_chain=native_service_chain)
            step.update(status=result['status'],city_run_id=result['run_id'])
            checkpoint=export_liquor_catalogue(output/('csv-'+code))
            step['csv_directory']=checkpoint['directory'];save()
            if result['status']=='blocked':progress['status']='blocked';break
            if result.get('reason')=='device_context_requires_review':
                progress.update(status='needs_review',reason='device_context_requires_review');break
            failures=failures+1 if result['status']=='needs_review' else 0
            if failures>=3:
                progress.update(status='needs_review',reason='three_consecutive_city_failures');break
        if progress['status']=='running':progress['status']='partial'
    except Exception as error:
        progress.update(status='needs_review',reason=type(error).__name__)
        if progress['steps'] and progress['steps'][-1]['status']=='running':progress['steps'][-1]['status']='needs_review'
        raise
    finally:
        progress['auto_running']=False
        try:progress['csv']=export_liquor_catalogue(output/'csv-final')['directory']
        finally:save()
    return progress
