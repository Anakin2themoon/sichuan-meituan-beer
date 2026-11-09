"""Local-first FastAPI control plane. Never marks demo observations as actual Meituan prices."""
import csv
from contextlib import asynccontextmanager
import io
import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from .settings import ROOT, current_mode
from .store import add_location, connect, init_db, ingest_products, now, page_bounds, rows

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield

app = FastAPI(title="四川美团啤酒价格采集系统", version="0.6.0", docs_url="/api/docs", lifespan=lifespan)

@app.get('/api/v1/collection/city-plan')
def sichuan_city_collection_plan():
    from .city_collection import city_plan
    return city_plan()

@app.get('/api/v1/collection/city-runs/{run_id}')
def city_collection_progress(run_id:str):
    run=rows('SELECT * FROM city_collection_runs WHERE id=?',(run_id,))
    if not run:raise HTTPException(404,'city_run_not_found')
    return {'run':run[0],'steps':rows('SELECT * FROM city_collection_steps WHERE run_id=? ORDER BY district_code',(run_id,))}

@app.get('/api/v1/schema/search-snapshot')
def search_snapshot_schema():
    from .search_snapshot import SearchSnapshot
    return SearchSnapshot.model_json_schema()

@app.get('/api/v1/chengdu-alcohol')
def chengdu_alcohol_report():
    from .chengdu_report import build_chengdu_report
    return build_chengdu_report()

@app.get('/api/v1/exports/chengdu-alcohol.json')
def chengdu_alcohol_json():
    from .chengdu_report import build_chengdu_report
    return build_chengdu_report()['snapshot']

@app.get('/api/v1/exports/chengdu-alcohol.csv')
def chengdu_alcohol_csv():
    from .chengdu_report import build_chengdu_report,csv_text,PRODUCT_FIELDS
    report=build_chengdu_report()
    fields=PRODUCT_FIELDS+['snapshot_id','city_context_id','fetched_at','sampling_location','price_semantics','region_basis','delivery_verified','only_alcohol_verified']
    return Response(csv_text(report['observations'],fields),media_type='text/csv; charset=utf-8',
                    headers={'Content-Disposition':'attachment; filename=chengdu_alcohol_beer_observations.csv'})

class CollectionTaskRequest(BaseModel):
    kind:Literal['native_address','food_directory','food_menu']
    channel:Literal['food','flash']='food'
    scope_key:str=Field(min_length=1,max_length=200)
    payload:dict[str,Any]

@app.get('/api/v1/collection/tasks')
def collection_tasks(page:int=1,page_size:int=30):
    from .collection_queue import summary
    page,page_size=page_bounds(page,page_size)
    return {'data':rows('''SELECT id,kind,channel,scope_key,status,attempt_count,reason,checkpoint_json,created_at,updated_at
                          FROM collection_tasks ORDER BY created_at DESC,id LIMIT ? OFFSET ?''',(page_size,(page-1)*page_size)),
            'meta':summary()}

@app.post('/api/v1/collection/tasks')
def enqueue_collection_task(req:CollectionTaskRequest):
    from .collection_queue import enqueue
    device=os.getenv('ANDROID_UDID')
    if not device:raise HTTPException(409,'configured_device_required')
    try:return enqueue(req.kind,device,req.channel,req.scope_key,req.payload)
    except ValueError as ex:raise HTTPException(422,str(ex)) from ex

@app.post('/api/v1/collection/tasks/{task_id}/cancel')
def cancel_collection_task(task_id:str):
    from .collection_queue import cancel
    try:cancel(task_id)
    except ValueError as ex:raise HTTPException(409,str(ex)) from ex
    return {'task_id':task_id,'status':'cancelled'}

@app.post('/api/v1/collection/run-one')
def run_one_collection_task():
    from .collection_worker import run_collection_once
    if not os.getenv('ANDROID_UDID'):raise HTTPException(409,'configured_device_required')
    try:return run_collection_once()
    except RuntimeError as ex:raise HTTPException(409,str(ex)) from ex

@app.get('/api/v1/collection/menu-sessions')
def menu_sessions(page:int=1,page_size:int=30):
    page,page_size=page_bounds(page,page_size)
    return {'data':rows('''SELECT ms.*,s.name shop_name,l.label location_label FROM menu_collection_sessions ms
        JOIN shops s ON s.id=ms.shop_id JOIN location_channel_confirmations lc ON lc.id=ms.confirmation_id
        JOIN locations l ON l.id=lc.location_id ORDER BY ms.updated_at DESC LIMIT ? OFFSET ?''',(page_size,(page-1)*page_size))}

@app.get('/api/v1/collection/qualified-prices')
def qualified_prices(page:int=1,page_size:int=30):
    page,page_size=page_bounds(page,page_size)
    return {'data':rows('''SELECT qp.*,pr.observed_at,pr.current_price,pr.confidence,p.source_sku_id,
        s.name shop_name,l.label location_label FROM qualified_price_proofs qp
        JOIN prices pr ON pr.id=qp.price_id JOIN products p ON p.id=pr.sku_id JOIN shops s ON s.id=p.shop_id
        JOIN locations l ON l.id=pr.location_id ORDER BY pr.observed_at DESC LIMIT ? OFFSET ?''',(page_size,(page-1)*page_size)),
        'meta':{'all_variants_verified':False,'full_platform_coverage':None}}

@app.get('/api/v1/collection/variant-inspections')
def menu_variant_inspections(page:int=1,page_size:int=30):
    page,page_size=page_bounds(page,page_size)
    return {'data':rows('''SELECT vi.*,s.name shop_name FROM menu_variant_inspections vi
        JOIN menu_collection_sessions ms ON ms.id=vi.session_id JOIN shops s ON s.id=ms.shop_id
        ORDER BY vi.observed_at DESC LIMIT ? OFFSET ?''',(page_size,(page-1)*page_size)),
        'meta':{'all_variants_verified':False}}

def observed_beer_rows(limit=200,offset=0):
    return rows('''SELECT mo.id,mo.observed_at,s.channel,s.name shop_name,l.label location_label,
        mo.product_name,mo.primary_display_raw,mo.primary_display_price,mo.price_semantics,
        mo.secondary_prices_json,mo.sales_raw,mo.variant_status,mo.evidence_id,mo.context_evidence_id
        FROM menu_ui_observations mo JOIN shops s ON s.id=mo.shop_id JOIN locations l ON l.id=mo.location_id
        WHERE mo.beer_classification='beer' AND s.origin='live_ui' AND l.source='live_ui'
        ORDER BY mo.observed_at DESC,mo.id LIMIT ? OFFSET ?''',(limit,offset))

@app.get('/api/v1/collection/beer-observations')
def observed_beer_prices(page:int=1,page_size:int=30):
    page,page_size=page_bounds(page,page_size)
    return {'data':observed_beer_rows(page_size,(page-1)*page_size),
            'meta':{'qualified_prices':False,'notice':'包含带条件金额；不是已核实普通标价或完整SKU。'}}

@app.get('/api/v1/system/integrations')
def integrations():
    return json.loads((ROOT/'config'/'github_integrations.json').read_text(encoding='utf-8'))

@app.get('/api/v1/collection/menu-backlog')
def collection_menu_backlog(page:int=1,page_size:int=30):
    from .province_collection import backlog_summary
    page,page_size=page_bounds(page,page_size)
    data=rows('''SELECT b.*,s.name shop_name,l.label location_label FROM menu_collection_backlog b
                          JOIN shops s ON s.id=b.shop_id JOIN locations l ON l.id=b.location_id
                          ORDER BY b.channel,b.location_id,s.name LIMIT ? OFFSET ?''',(page_size,(page-1)*page_size))
    from .merchant_focus import classify_merchant
    for item in data:item['alcohol_retail_candidate']=classify_merchant(item['shop_name'])['include_candidate']
    return {'data':data,'meta':backlog_summary()}

@app.get('/api/v1/retail-observations/{session_id}/variant-plan')
def retail_variant_inspection_plan(session_id:str,limit:int=100):
    from .variant_catalogue import retail_variant_plan
    try:return retail_variant_plan(session_id,limit)
    except ValueError as ex:raise HTTPException(422,str(ex)) from ex

@app.get('/api/v1/merchant-export-observations')
def merchant_export_observations(include_demo:bool=False,page:int=1,page_size:int=30):
    page,page_size=page_bounds(page,page_size)
    where='1=1' if include_demo else "origin!='synthetic'"
    return {'data':rows('SELECT * FROM merchant_export_observations WHERE '+where+' ORDER BY observed_at DESC,id LIMIT ? OFFSET ?',
                        (page_size,(page-1)*page_size)),
            'meta':{'page':page,'page_size':page_size,'qualified_prices':False,'channel_verified':False,
                    'notice':'授权商家后台商品导出观测；不等同于消费者端展示标价或四川店铺覆盖。'}}

@app.get("/")
def home():
    return FileResponse(ROOT/"static"/"index.html")

@app.get("/static/style.css")
def styles():
    return FileResponse(ROOT/"static"/"style.css", media_type="text/css")

@app.get("/static/app.js")
def script():
    return FileResponse(ROOT/"static"/"app.js", media_type="text/javascript")

@app.get("/api/v1/health")
def health():
    with connect() as c:
        c.execute("SELECT 1").fetchone()
    return {"ok":True, "mode":current_mode(), "time":now(), "db":"reachable", "live_verified":False}


@app.get("/api/v1/system/device-state")
def device_state():
    from .device_gate import gate_path
    udid=os.getenv("ANDROID_UDID")
    if not udid:
        return {"configured":False,"stop_active":None,"reason":None}
    path=gate_path(udid)
    if not path.exists():
        return {"configured":True,"stop_active":False,"reason":None}
    try:
        report=json.loads(path.read_text(encoding="utf-8"))
    except (OSError,ValueError):
        return {"configured":True,"stop_active":True,"reason":"停止记录无法读取，需要人工复核"}
    stopped=report.get("status") not in {"clear","manually_resumed"}
    return {"configured":True,"stop_active":stopped,"reason":report.get("reason") if stopped else None,
            "observed_at":report.get("observed_at")}

@app.get("/api/v1/system/capabilities")
def capabilities():
    return {"demo_mode":True,"live_app_verified":False,"channels":["flash","food"],
            "implementation":{"webui":"implemented","sqlite":"implemented","csv":"implemented",
            "import_json":"implemented","ui_probe":"真实探针已运行；需要在线AVD",
            "shop_discovery":"外卖已读取真实目录快照；全量自动遍历尚未验证",
            "native_location":"外卖公共地点选择与渠道回读已实测；闪购待验证",
            "menu_observations":"已读取真实菜单卡片，区分新客价；全部分类与规格未验证",
            "bounded_menu_worker":"已实现有界分类读取、检查点与本地报价核验；全部规格未验证",
            "collection_queue":"已实现单设备租约、事件记录、过期转待复核，不自动重试",
            "full_menu_enumeration":"全部分类及SKU规格尚未通过真实验收",
            "province_183_districts":"loaded 183 code/name; addresses remain unverified","postgresql":"planned; SQLite MVP"},
            "warning":"演示数据不可用于真实四川价格分析；全量店铺覆盖尚未实测。"}

def demo_allowed(include_demo:bool | None) -> bool:
    return (current_mode()=="demo") if include_demo is None else include_demo

def origin_clause(include_demo:bool, alias="p"):
    return ("1=1" if include_demo else f"{alias}.origin NOT IN ('fixture','synthetic')")

@app.get("/api/v1/dashboard")
def dashboard(include_demo:bool|None=None):
    include_demo=demo_allowed(include_demo)
    where=origin_clause(include_demo,"p")
    visit_origin=origin_clause(include_demo,"vs")
    stats=rows(f"""SELECT (SELECT count(DISTINCT s.id) FROM shops s WHERE s.origin NOT IN ('fixture','synthetic') OR ?) shops_seen,
      (SELECT count(DISTINCT v.shop_id) FROM shop_visits v JOIN shops vs ON vs.id=v.shop_id
       WHERE v.menu_status='complete' AND {visit_origin}) shops_checked,
      (SELECT count(DISTINCT v.shop_id) FROM shop_visits v JOIN shops vs ON vs.id=v.shop_id
       WHERE {visit_origin}) shops_visited,
      (SELECT count(DISTINCT p.shop_id) FROM products p WHERE p.category='beer' AND {where}) beer_shops,
      (SELECT count(*) FROM products p WHERE p.category='beer' AND {where}) beer_skus,
      (SELECT count(DISTINCT pr.sku_id) FROM prices pr JOIN products p ON p.id=pr.sku_id WHERE p.category='beer' AND {where}) priced_skus,
      (SELECT count(*) FROM jobs WHERE status='blocked') blocked_jobs,
      (SELECT count(*) FROM reviews WHERE status='open') open_reviews""",(1 if include_demo else 0,))[0]
    by_channel=rows(f"SELECT s.channel,COUNT(DISTINCT p.id) beer_skus FROM products p JOIN shops s ON s.id=p.shop_id WHERE p.category='beer' AND {where} GROUP BY s.channel")
    return {"data":stats,"by_channel":by_channel,"meta":{"mode":current_mode(),"include_demo":include_demo,"shop_universe_known":False,"real_province_coverage_pct":None}}

@app.get("/api/v1/areas")
def areas(level: Literal["province","city","district"] | None=None, parent_code:str|None=None):
    filters=[];params: list[str]=[]
    if level:filters.append("level=?");params.append(level)
    if parent_code:filters.append("parent_code=?");params.append(parent_code)
    sql="SELECT * FROM areas"+(" WHERE "+" AND ".join(filters) if filters else "")+" ORDER BY code"
    return {"data":rows(sql,params),"meta":{"districts_seeded":183,"sichuan_districts_expected":183,"complete":True}}

class LocationIn(BaseModel):
    label:str=Field(min_length=1,max_length=140)
    city_code:str="510100"
    district_code:str|None=None
    address:str|None=None

@app.get("/api/v1/locations")
def locations():return {"data":rows("SELECT * FROM locations ORDER BY created_at DESC LIMIT 500")}

@app.post("/api/v1/locations",status_code=201)
def create_location(l:LocationIn):
    if not rows("SELECT 1 FROM areas WHERE code=? AND level='city'",(l.city_code,)):
        raise HTTPException(422,"unknown city code")
    if l.district_code and not rows("SELECT 1 FROM areas WHERE code=? AND parent_code=? AND level='district'",(l.district_code,l.city_code)):
        raise HTTPException(422,"unknown district or wrong parent")
    k=add_location(l.label,city_code=l.city_code,district_code=l.district_code,address=l.address)
    return {"id":k,"status":"unverified","message":"采样地址已登记；尚未在美团 App 验证可配送。"}

@app.get("/api/v1/shops")
def shops(channel:Literal["flash","food"]|None=None, q:str="", include_demo:bool|None=None,page:int=1,page_size:int=30):
    page,page_size=page_bounds(page,page_size); where=["1=1"];args: list[Any]=[]
    if not demo_allowed(include_demo):where.append("origin NOT IN ('fixture','synthetic')")
    if channel:where.append("channel=?");args.append(channel)
    if q:where.append("(name LIKE ? OR address LIKE ?)");args += [f"%{q}%"]*2
    clause=" AND ".join(where)
    total=rows("SELECT COUNT(*) n FROM shops WHERE "+clause,args)[0]["n"]
    data=rows(f"SELECT * FROM shops WHERE {clause} ORDER BY name LIMIT ? OFFSET ?",args+[page_size,(page-1)*page_size])
    return {"data":data,"meta":{"total":total,"page":page,"page_size":page_size}}

@app.get("/api/v1/shops/{shop_id}")
def shop_detail(shop_id:str):
    sh=rows("SELECT * FROM shops WHERE id=?",(shop_id,))
    if not sh:raise HTTPException(404,"shop not found")
    return {"data":sh[0],"products":rows("SELECT * FROM products WHERE shop_id=?",(shop_id,)),"discoveries":rows("SELECT * FROM discoveries WHERE shop_id=?",(shop_id,)),
            "visits":rows("SELECT * FROM shop_visits WHERE shop_id=? ORDER BY checked_at DESC LIMIT 50",(shop_id,))}


@app.get("/api/v1/shops/{shop_id}/menu-observations")
def menu_observations(shop_id:str,page:int=1,page_size:int=50):
    if not rows("SELECT 1 FROM shops WHERE id=?",(shop_id,)):
        raise HTTPException(404,"shop not found")
    page,page_size=page_bounds(page,page_size)
    return {"data":rows("SELECT * FROM menu_ui_observations WHERE shop_id=? ORDER BY observed_at DESC,id LIMIT ? OFFSET ?",
                        (shop_id,page_size,(page-1)*page_size)),
            "meta":{"page":page,"page_size":page_size,"qualified_beer_skus":False,
                    "notice":"可见菜单观测；完整分类与SKU规格尚未验证。"}}

@app.get("/api/v1/products")
def products(channel:Literal["flash","food"]|None=None,q:str="",brand:str="", include_demo:bool|None=None,page:int=1,page_size:int=40):
    page,page_size=page_bounds(page,page_size)
    where=["p.category='beer'",origin_clause(demo_allowed(include_demo),"p")];args: list[Any]=[]
    if channel:where.append("s.channel=?");args.append(channel)
    if q:where.append("(p.name LIKE ? OR s.name LIKE ?)");args.extend([f"%{q}%"]*2)
    if brand:where.append("p.brand=?");args.append(brand)
    w=" AND ".join(where)
    base=" FROM products p JOIN shops s ON s.id=p.shop_id "
    total=rows("SELECT count(*) n"+base+"WHERE "+w,args)[0]["n"]
    data=rows("""SELECT p.*,s.name shop_name,s.channel,s.address shop_address,
             (SELECT current_price FROM prices pr WHERE pr.sku_id=p.id ORDER BY observed_at DESC,id DESC LIMIT 1) current_price,
             (SELECT price_per_500ml FROM prices pr WHERE pr.sku_id=p.id ORDER BY observed_at DESC,id DESC LIMIT 1) price_per_500ml,
             (SELECT observed_at FROM prices pr WHERE pr.sku_id=p.id ORDER BY observed_at DESC,id DESC LIMIT 1) last_seen,
             (SELECT raw_text FROM sales sa WHERE sa.sku_id=p.id ORDER BY observed_at DESC LIMIT 1) sales_raw
             """+base+"WHERE "+w+" ORDER BY p.created_at DESC,p.name LIMIT ? OFFSET ?",args+[page_size,(page-1)*page_size])
    return {"data":data,"meta":{"total":total,"page":page,"page_size":page_size}}


@app.get("/api/v1/retail-observations")
def retail_observations(page:int=1,page_size:int=20):
    page,page_size=page_bounds(page,page_size)
    sessions=rows("SELECT * FROM retail_ui_sessions ORDER BY observed_at DESC,id LIMIT ? OFFSET ?",
                  (page_size,(page-1)*page_size))
    for session in sessions:
        session["cards"]=rows("SELECT * FROM retail_ui_observations WHERE session_id=? ORDER BY observed_at,id",(session["id"],))
        session["variants"]=rows("SELECT * FROM retail_variant_observations WHERE session_id=? ORDER BY observed_at,id",(session["id"],))
    return {"data":sessions,"meta":{"total":rows("SELECT count(*) n FROM retail_ui_sessions")[0]["n"],
            "page":page,"page_size":page_size,"qualified_beer_skus":False,"location_verified":False,
            "notice":"补充搜索进入的零售页面；频道及采样地址待确认，不计入正式价格和覆盖统计。"}}

@app.get("/api/v1/products/{sku_id}/prices")
def price_history(sku_id:str):
    if not rows("SELECT 1 FROM products WHERE id=?",(sku_id,)): raise HTTPException(404,"product not found")
    return {"data":rows("SELECT p.*,l.label location_name FROM prices p LEFT JOIN locations l ON p.location_id=l.id WHERE p.sku_id=? ORDER BY p.observed_at DESC",(sku_id,))}

@app.get("/api/v1/sales")
def sales(include_demo:bool|None=None,page:int=1,page_size:int=40):
    page,page_size=page_bounds(page,page_size)
    where="1=1" if demo_allowed(include_demo) else "sa.origin NOT IN ('synthetic','fixture')"
    return {"data":rows(f"SELECT sa.*,p.name product_name,s.name shop_name FROM sales sa LEFT JOIN products p ON p.id=sa.sku_id LEFT JOIN shops s ON s.id=sa.shop_id WHERE {where} ORDER BY observed_at DESC LIMIT ? OFFSET ?",(page_size,(page-1)*page_size))}

@app.get("/api/v1/coverage")
def coverage(include_demo:bool|None=None):
    allowed=demo_allowed(include_demo)
    data=rows("SELECT code,name FROM areas WHERE level='city' ORDER BY code")
    # Store city of observation is inferred only via explicitly registered sampling locations.
    for a in data:
        clause="" if allowed else "AND s.origin NOT IN ('fixture','synthetic')"
        a["locations"]=rows(
            "SELECT COUNT(*) n FROM locations WHERE city_code=?" + ("" if allowed else " AND source NOT IN ('fixture','synthetic')"),
            (a["code"],))[0]["n"]
        a["observed_shops"]=rows(f"""SELECT COUNT(DISTINCT d.shop_id) n FROM discoveries d JOIN locations l ON l.id=d.location_id JOIN shops s ON s.id=d.shop_id WHERE l.city_code=? {clause}""",(a["code"],))[0]["n"]
        a["menu_completed"]=rows("SELECT COUNT(*) n FROM shop_visits v JOIN locations l ON l.id=v.location_id WHERE l.city_code=? AND v.menu_status='complete'",(a["code"],))[0]["n"]
    return {"data":data,"meta":{"total_cities":21,"expected_districts":183,"districts_included":183,
          "platform_shop_coverage_percent":None,"note":"门店总量未知，不提供虚构的全省门店覆盖率。"}}


@app.get("/api/v1/collection/plan")
def collection_plan():
    from .province import province_plan
    return province_plan()


class SamplingPlanIn(BaseModel):
    slots: list[Literal["commercial","residential","supplement"]] = Field(default=["commercial"], min_length=1, max_length=3)


@app.post("/api/v1/sampling/plan")
def seed_address_plan(request: SamplingPlanIn):
    from .sampling import seed_sampling_plan
    return seed_sampling_plan(tuple(dict.fromkeys(request.slots)))


@app.get("/api/v1/sampling/plan")
def get_address_plan():
    from .sampling import sampling_plan
    return sampling_plan()


@app.get("/api/v1/sampling/candidates")
def get_address_candidates(target_id:str|None=None,page:int=1,page_size:int=50):
    page,page_size=page_bounds(page,page_size)
    condition="EXISTS (SELECT 1 FROM sampling_candidate_observations o WHERE o.candidate_id=c.id AND o.target_id=?)" if target_id else "1=1"
    args=[target_id] if target_id else []
    total=rows("SELECT count(*) n FROM sampling_candidates c WHERE "+condition,args)[0]["n"]
    candidates=rows("SELECT c.* FROM sampling_candidates c WHERE "+condition+" ORDER BY c.city_code,c.district_code,c.id LIMIT ? OFFSET ?",args+[page_size,(page-1)*page_size])
    return {"data":candidates,"meta":{"total":total,"page":page,"page_size":page_size,
                                    "delivery_verified":False,"notice":"公共地点候选不等于有效配送地址。"}}

class JobIn(BaseModel):
    job_type:Literal["UI_PROBE","SHOP_DISCOVERY","SHOP_MENU_FULL","PRICE_REFRESH","IMPORT_FIXTURE"]
    channel:Literal["flash","food"]|None=None
    location_id:str|None=None

@app.get("/api/v1/jobs")
def jobs(status:str|None=None):
    if status:return {"data":rows("SELECT * FROM jobs WHERE status=? ORDER BY created_at DESC LIMIT 200",(status,))}
    return {"data":rows("SELECT * FROM jobs ORDER BY created_at DESC LIMIT 200")}

@app.post("/api/v1/jobs",status_code=201)
def create_job(j:JobIn):
    if j.location_id and not rows("SELECT 1 FROM locations WHERE id=?",(j.location_id,)):
        raise HTTPException(422,"unknown location")
    # No UI selector/profile is validated; do not queue fake live crawl jobs.
    is_unimplemented=j.job_type in {"SHOP_DISCOVERY","SHOP_MENU_FULL","PRICE_REFRESH"}
    status="blocked" if is_unimplemented else "queued"
    reason="真实美团页面选择器尚未验证；不得冒充已能自动遍历店铺。" if is_unimplemented else None
    job_id=uuid4().hex
    with connect() as c:
        c.execute("INSERT INTO jobs(id,job_type,channel,location_id,status,config_json,created_at,updated_at,error) VALUES(?,?,?,?,?,?,?,?,?)",
                  (job_id,j.job_type,j.channel,j.location_id,status,"{}",now(),now(),reason))
    return {"id":job_id,"status":status,"reason":reason}

@app.post("/api/v1/jobs/{job_id}/cancel")
def cancel_job(job_id:str):
    with connect() as c:
        r=c.execute("UPDATE jobs SET status='cancelled',updated_at=? WHERE id=? AND status='queued'",(now(),job_id))
        if r.rowcount!=1:raise HTTPException(409,"only queued jobs can be cancelled")
    return {"id":job_id,"status":"cancelled"}

@app.get("/api/v1/reviews")
def reviews():return {"data":rows("SELECT * FROM reviews ORDER BY created_at DESC LIMIT 200")}

class ImportRequest(BaseModel):
    payload:dict[str,Any]
    origin:Literal["user_import","fixture"]="user_import"

@app.post("/api/v1/imports/json")
def import_json(req:ImportRequest):
    items=req.payload.get("products",[])
    if not isinstance(items,list) or len(items)>5000:
        raise HTTPException(422,"products must be an array with at most 5000 items")
    if 'appid' in req.payload or 'api' in req.payload:
        from .search_snapshot import import_snapshot
        try:return {'data':import_snapshot(req.payload,origin=req.origin),'meta':{'staging_only':True}}
        except ValueError as ex:raise HTTPException(422,str(ex)) from ex
    return {"data":ingest_products(req.payload,origin=req.origin),"meta":{"note":"user_import is not asserted as verified live UI capture"}}

def csv_cell(x):
    value="" if x is None else str(x)
    # Avoid spreadsheet formula injection in Excel even for CSV.
    if value.lstrip().startswith(("=","+","-","@","\t","\r")):
        return "'"+value
    return value

@app.get('/api/v1/exports/beer-observations.csv')
def export_beer_observations():
    headers=['observed_at','channel','shop_name','location_label','product_name','primary_display_raw',
             'primary_display_price','price_semantics','secondary_prices_json','sales_raw','variant_status',
             'evidence_id','context_evidence_id']
    out=io.StringIO();writer=csv.writer(out);writer.writerow(headers)
    offset=0
    while True:
        batch=observed_beer_rows(500,offset)
        for item in batch:writer.writerow([csv_cell(item.get(k)) for k in headers])
        if len(batch)<500:break
        offset+=len(batch)
    return Response('\ufeff'+out.getvalue(),media_type='text/csv; charset=utf-8',
                    headers={'Content-Disposition':'attachment; filename=beer_observations_unqualified.csv'})

@app.get("/api/v1/exports/prices.csv")
def export_prices(include_demo:bool|None=None):
    where=origin_clause(demo_allowed(include_demo),"p")
    result=rows("""SELECT pr.observed_at,pr.origin,s.channel,s.name shop_name,s.address shop_address,
         p.name product_name,p.brand,p.volume_ml,p.pack_count,p.source_spu_id,p.source_sku_id,
         pr.current_price,pr.list_price,pr.strikethrough_price,pr.price_per_500ml,
         l.label sampling_location,pr.confidence,p.id sku_key,s.id shop_key,
         qp.variant_json,qp.selection_basis,qp.evidence_id,qp.session_id
         FROM prices pr JOIN products p ON pr.sku_id=p.id JOIN shops s ON s.id=p.shop_id
         LEFT JOIN locations l ON l.id=pr.location_id LEFT JOIN qualified_price_proofs qp ON qp.price_id=pr.id
         WHERE p.category='beer' AND """+where+" ORDER BY pr.observed_at DESC")
    headers=["observed_at","origin","channel","shop_name","shop_address","product_name","brand","volume_ml","pack_count","source_spu_id","source_sku_id","current_price","list_price","strikethrough_price","price_per_500ml","sampling_location","confidence","sku_key","shop_key","variant_json","selection_basis","evidence_id","session_id"]
    out=io.StringIO();w=csv.writer(out);w.writerow(headers)
    for item in result:w.writerow([csv_cell(item.get(k)) for k in headers])
    return Response(content="\ufeff"+out.getvalue(),media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition":"attachment; filename=sichuan_beer_price_snapshots.csv"})

@app.post("/api/v1/jobs/run-one")
def run_one_job():
    from .worker import run_once
    return {"data":run_once()}
