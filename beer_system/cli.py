import argparse
import json
import os
import sys
from pathlib import Path
from .store import init_db, ingest_products, seed_demo
from .probe import capture_live, doctor
from .worker import run_once

def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap=argparse.ArgumentParser(description="四川啤酒采集系统 CLI")
    ap.add_argument("command",choices=["region-plan","collect-region","init","backup-db","seed-demo","doctor","probe","selector-inspect","collect-demo","province-plan","city-plan","collect-city","seed-sampling","sampling-plan","replay-poi","confirm-food-location","register-food-directory","record-retail-pages","navigate-food-address","discover-food-directory","collect-province","collect-current-menu","collection-worker-once","menu-backlog","import-campfire-products","import-search-snapshot","chengdu-alcohol-report","export-liquor-catalogue","collect-liquor-province","bind-flash-city","collect-flash-alcohol","collect-flash-shops","open-flash-shop","collect-flash-store-menu","collect-chengdu-alcohol","import-json","worker-once","serve"])
    ap.add_argument("--file",help="input JSON file")
    ap.add_argument("--channel",choices=["flash","food"],default="flash")
    ap.add_argument("--origin",choices=["user_import","fixture"],default="user_import")
    ap.add_argument("--output",help="local JSON report path")
    ap.add_argument("--slot", action="append", choices=["commercial","residential","supplement"])
    ap.add_argument("--target-id")
    ap.add_argument("--poi-file")
    ap.add_argument("--location-id")
    ap.add_argument("--confirmation-id")
    ap.add_argument("--page-file",action="append",help="Reviewed retail menu or variant capture; repeat for each page")
    ap.add_argument("--navigation-reviewed",action="store_true")
    ap.add_argument("--district-code")
    ap.add_argument("--query",help="Public POI query within the selected district")
    ap.add_argument("--page-limit",type=int,default=3)
    ap.add_argument("--observed-at",help="Declared collection timestamp, including timezone")
    ap.add_argument("--authorized-merchant-export",action="store_true")
    ap.add_argument("--backend",choices=['appium','uiautomator2'],default='appium')
    ap.add_argument('--city-code')
    ap.add_argument('--target-limit',type=int,default=1)
    ap.add_argument('--execute',action='store_true')
    ap.add_argument('--shop-id')
    ap.add_argument('--action-limit',type=int,default=30)
    ap.add_argument('--city-context-id')
    ap.add_argument('--public-point-id',action='append')
    ap.add_argument('--district-limit',type=int,default=20)
    ap.add_argument('--include-covered',action='store_true')
    ap.add_argument('--product-scope',choices=['beer','all'],default='beer')
    ap.add_argument('--session-id')
    ap.add_argument('--store-name')
    ap.add_argument('--category')
    ap.add_argument('--traverse-categories',action='store_true')
    ap.add_argument('--pages-per-category',type=int,default=4)
    ap.add_argument('--category-limit',type=int,default=30)
    ap.add_argument('--menu-shop-limit',type=int,default=1)
    ap.add_argument('--menu-page-limit',type=int,default=30)
    ap.add_argument('--native-service-chain',action=argparse.BooleanOptionalAction,default=True)
    ap.add_argument('--region')
    ap.add_argument('--province')
    ap.add_argument('--city')
    ap.add_argument('--store-limit',type=int,default=10)
    ap.add_argument('--store-offset',type=int,default=0)
    ap.add_argument('--all-stores',action='store_true',help='Schedule all matching workbook stores in this region')
    ap.add_argument('--all-regions',action='store_true',help='Include every business region including unassigned stores')
    ap.add_argument('--retry-rounds',type=int,default=3,help='Total attempts per store, 1..5 including first attempt')
    ap.add_argument('--retry-delay',type=float,default=15,help='Backoff seconds between rounds, 0..60')
    ap.add_argument('--resume',action='store_true',help='Resume existing region output; same input and parameters required')
    a=ap.parse_args()
    if a.command in {'region-plan','collect-region'}:
        from .region_collection import collect_region
        if not a.file:ap.error('--file (region workbook) is required')
        init_db()
        report=collect_region(a.file,a.output,region=a.region,province=a.province,city=a.city,
            execute=a.execute and a.command=='collect-region',store_limit=None if a.all_stores else a.store_limit,store_offset=a.store_offset,
            district_limit=a.district_limit,page_limit=a.page_limit,menu_page_limit=a.menu_page_limit,
            retry_rounds=a.retry_rounds,retry_delay=a.retry_delay,resume=a.resume,all_regions=a.all_regions)
        print(json.dumps(report,ensure_ascii=False,indent=2))
    elif a.command=="init":init_db();print("database initialized")
    elif a.command in {'collect-flash-shops','open-flash-shop','collect-flash-store-menu'}:
        init_db()
        if a.command=='collect-flash-store-menu':
            if not a.session_id:ap.error('--session-id is required')
            from .flash_store_menu import collect_store_pages
            report=collect_store_pages(a.session_id,page_limit=a.page_limit,output=Path(a.output) if a.output else None,
                category=a.category,traverse_categories=a.traverse_categories,
                pages_per_category=a.pages_per_category,category_limit=a.category_limit)
        else:
            if not a.city_context_id:ap.error('--city-context-id is required')
            from .flash_shops import collect_shop_search,open_visible_specialist
            if a.command=='open-flash-shop':
                if not a.store_name:ap.error('--store-name is required')
                report=open_visible_specialist(a.city_context_id,a.store_name,a.query or '酒行')
            else:
                report=collect_shop_search(a.city_context_id,a.query or '酒行',page_limit=a.page_limit,
                    output=Path(a.output) if a.output else None)
        if a.output:
            path=Path(a.output);path.parent.mkdir(parents=True,exist_ok=True)
            path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps(report,ensure_ascii=False,indent=2))
    elif a.command in {'city-plan','collect-city'}:
        from .city_collection import city_plan,collect_city
        init_db()
        report=(city_plan() if a.command=='city-plan' else collect_city(a.city_code or '510100',limit=a.district_limit,
            page_limit=a.page_limit,include_covered=a.include_covered,execute=a.execute,output=Path(a.output) if a.output else None,
            product_scope=a.product_scope,menu_shop_limit=a.menu_shop_limit if a.product_scope=='all' else 0,
            menu_page_limit=a.menu_page_limit,native_service_chain=a.native_service_chain))
        if a.output:
            target=Path(a.output);target.parent.mkdir(parents=True,exist_ok=True)
            target.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps(report,ensure_ascii=False,indent=2))
    elif a.command in {'bind-flash-city','collect-flash-alcohol','collect-chengdu-alcohol'}:
        init_db()
        if a.command=='bind-flash-city':
            if not a.file or not a.page_file or len(a.page_file)!=1:ap.error('--file (main) and one --page-file (flash address) are required')
            from .flash_alcohol import bind_visible_chengdu
            report=bind_visible_chengdu(Path(a.file),Path(a.page_file[0]))
        elif a.command=='collect-flash-alcohol':
            if not a.city_context_id:ap.error('--city-context-id is required')
            from .flash_alcohol import collect_visible_flash
            report=collect_visible_flash(a.city_context_id,a.page_limit)
        else:
            if not a.public_point_id or not a.output:ap.error('--public-point-id (repeat) and --output progress.json are required')
            from .chengdu_collection import collect_known_chengdu_points
            report=collect_known_chengdu_points(a.public_point_id,Path(a.output),a.page_limit)
        if a.output:
            target=Path(a.output);target.parent.mkdir(parents=True,exist_ok=True)
            target.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps(report,ensure_ascii=False,indent=2))
    elif a.command=='import-search-snapshot':
        if not a.file:ap.error('--file is required')
        from .search_snapshot import import_snapshot_file
        init_db();print(json.dumps(import_snapshot_file(Path(a.file),origin=a.origin),ensure_ascii=False,indent=2))
    elif a.command=='collect-liquor-province':
        if not a.output:ap.error('--output (new run directory) is required')
        from .province_liquor import collect_liquor_province
        init_db();report=collect_liquor_province(Path(a.output),execute=a.execute,city_codes=[a.city_code] if a.city_code else None,
            page_limit=a.page_limit,include_covered=a.include_covered,menu_shop_limit=a.menu_shop_limit,
            menu_page_limit=a.menu_page_limit,native_service_chain=a.native_service_chain)
        print(json.dumps(report,ensure_ascii=False,indent=2))
    elif a.command=='export-liquor-catalogue':
        if not a.output:ap.error('--output (new directory) is required')
        from .liquor_catalogue import export_liquor_catalogue
        init_db();print(json.dumps(export_liquor_catalogue(Path(a.output)),ensure_ascii=False,indent=2))
    elif a.command=='chengdu-alcohol-report':
        if not a.output:ap.error('--output (new directory) is required')
        from .chengdu_report import export_chengdu_report
        init_db();print(json.dumps(export_chengdu_report(Path(a.output)),ensure_ascii=False,indent=2))
    elif a.command=='backup-db':
        if not a.output:ap.error('--output is required')
        from .backup import backup_database
        print(json.dumps(backup_database(Path(a.output)),ensure_ascii=False,indent=2))
    elif a.command=="seed-demo":print(json.dumps(seed_demo(),ensure_ascii=False,indent=2))
    elif a.command in {'collect-current-menu','collection-worker-once'}:
        init_db()
        if a.command=='collect-current-menu':
            if not a.shop_id or not a.confirmation_id:ap.error('--shop-id --confirmation-id are required')
            from .live_menu import run_food_menu
            report=run_food_menu(a.shop_id,a.confirmation_id,a.page_limit,a.action_limit)
        else:
            from .collection_worker import run_collection_once
            report=run_collection_once()
        if a.output:
            Path(a.output).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps(report,ensure_ascii=False,indent=2))
    elif a.command in {'collect-province','menu-backlog'}:
        from .province_collection import collect_province,sync_menu_backlog
        init_db()
        report=(collect_province(a.city_code,a.channel,a.target_limit,execute=a.execute)
                if a.command=='collect-province' else sync_menu_backlog())
        if a.output:
            path=Path(a.output);path.parent.mkdir(parents=True,exist_ok=True)
            path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps(report,ensure_ascii=False,indent=2))
    elif a.command=="import-campfire-products":
        if not all((a.file,a.district_code,a.observed_at)):ap.error('--file --district-code --observed-at are required')
        from .campfire_bridge import import_product_csv
        init_db()
        print(json.dumps(import_product_csv(Path(a.file),a.district_code,a.observed_at,
                         authorized=a.authorized_merchant_export),ensure_ascii=False,indent=2))
    elif a.command=="doctor":
        report=doctor()
        if a.output:
            target=Path(a.output);target.parent.mkdir(parents=True,exist_ok=True)
            target.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
        print(json.dumps(report,ensure_ascii=False,indent=2))
    elif a.command=="selector-inspect":
        if not a.file:ap.error("--file is required")
        from .selectors import inspect_xml
        from .settings import ROOT
        report=inspect_xml(Path(a.file))
        target=Path(a.output) if a.output else ROOT/"data"/"selector_candidates.json"
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
        print(json.dumps({"output":str(target),"candidates":len(report["candidates"])}))
    elif a.command=="collect-demo":
        from .collector_demo import collect_demo
        from .settings import ROOT
        report=collect_demo(a.channel)
        target=Path(a.output) if a.output else ROOT/"data"/("collection_demo_"+a.channel+".json")
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
        print(json.dumps({"origin":"synthetic","output":str(target),"shops":len(report["visits"])}))
    elif a.command=="province-plan":
        from .province import province_plan
        init_db()
        report=province_plan()
        if a.output:
            target=Path(a.output);target.parent.mkdir(parents=True,exist_ok=True)
            target.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
        print(json.dumps({k:v for k,v in report.items() if k!="data"},ensure_ascii=False,indent=2))
    elif a.command in {"seed-sampling","sampling-plan"}:
        from .sampling import seed_sampling_plan, sampling_plan
        init_db()
        report = seed_sampling_plan(tuple(a.slot or ["commercial"])) if a.command=="seed-sampling" else sampling_plan()
        if a.output:
            target=Path(a.output);target.parent.mkdir(parents=True,exist_ok=True)
            target.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
        print(json.dumps({k:v for k,v in report.items() if k!="city_groups"},ensure_ascii=False,indent=2))
    elif a.command=="replay-poi":
        if not a.file:ap.error("--file is required")
        from .native_poi import replay_poi_capture
        init_db()
        report=replay_poi_capture(Path(a.file),a.target_id)
        print(json.dumps(report,ensure_ascii=False,indent=2))
    elif a.command=="confirm-food-location":
        if not all((a.file,a.poi_file,a.location_id,a.target_id)):
            ap.error("--file --poi-file --location-id --target-id are required")
        from .food_live import confirm_food_location
        init_db()
        print(json.dumps(confirm_food_location(Path(a.file),Path(a.poi_file),a.location_id,a.target_id),ensure_ascii=False,indent=2))
    elif a.command=="register-food-directory":
        if not a.file or not a.confirmation_id:ap.error("--file and --confirmation-id are required")
        from .food_live import register_food_directory
        init_db()
        print(json.dumps(register_food_directory(Path(a.file),a.confirmation_id),ensure_ascii=False,indent=2))
    elif a.command=="discover-food-directory":
        if not a.confirmation_id:ap.error("--confirmation-id is required")
        from .live_food_discovery import run_food_discovery
        init_db();report=run_food_discovery(a.confirmation_id,a.page_limit)
        if a.output:
            path=Path(a.output);path.parent.mkdir(parents=True,exist_ok=True)
            path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
        print(json.dumps(report,ensure_ascii=False,indent=2))
    elif a.command=="navigate-food-address":
        if not a.district_code:ap.error("--district-code is required")
        from .live_address import run_food_address
        from .location_navigation import AddressTarget
        from .store import rows
        from .sampling import seed_sampling_plan
        init_db();seed_sampling_plan()
        areas=rows("""SELECT a.code,a.name,c.code city_code,c.name city_name FROM areas a
                      JOIN areas c ON c.code=a.parent_code WHERE a.code=? AND a.level='district'""",(a.district_code,))
        if not areas:ap.error("unknown Sichuan district code")
        area=areas[0]
        target=AddressTarget(area["city_code"],area["city_name"],area["code"],area["name"],
                             a.query or (area["city_name"]+" "+area["name"]+" 商场"),"food")
        report=run_food_address(target)
        if a.output:
            path=Path(a.output);path.parent.mkdir(parents=True,exist_ok=True)
            path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
        print(json.dumps(report,ensure_ascii=False,indent=2))
    elif a.command=="record-retail-pages":
        if not a.file or not a.page_file:ap.error("--file (shop header) and --page-file are required")
        from .retail_observations import record_retail_pages
        init_db()
        print(json.dumps(record_retail_pages(Path(a.file),[Path(p) for p in a.page_file],
                         navigation_reviewed=a.navigation_reviewed),ensure_ascii=False,indent=2))
    elif a.command=="probe":
        init_db()
        if a.backend=='uiautomator2':
            from .u2_probe import capture_u2
            report=capture_u2(a.channel)
        else:report=capture_live(a.channel)
        print(json.dumps(report,ensure_ascii=False,indent=2))
    elif a.command=="import-json":
        if not a.file:ap.error("--file is required")
        init_db();blob=json.loads(Path(a.file).read_text(encoding='utf-8-sig'))
        if 'appid' in blob or 'api' in blob:
            from .search_snapshot import import_snapshot
            report=import_snapshot(blob,origin=a.origin)
        else:report=ingest_products(blob,origin=a.origin)
        print(json.dumps(report,ensure_ascii=False,indent=2))
    elif a.command=="worker-once":init_db();print(json.dumps(run_once(),ensure_ascii=False,indent=2))
    elif a.command=="serve":
        import uvicorn
        uvicorn.run("beer_system.app:app",host=os.getenv("BEER_HOST","127.0.0.1"),port=int(os.getenv("BEER_PORT","8000")))
if __name__=="__main__":main()
