"""Chengdu alcohol-retail candidate exports, with unverified evidence separate."""
import csv
import io
import json
from collections import Counter
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from .merchant_focus import classify_merchant
from .store import rows,now
from .price_quality import screen_price,policy as price_policy

PRODUCT_FIELDS=['name','store','price','original_price','sales','delivery','spu_id','sku_id','image']


def common(values):
    unique={json.dumps(v,sort_keys=True) for v in values}
    return json.loads(next(iter(unique))) if len(unique)==1 else None


def exported_product(item):
    result={key:item[key] for key in PRODUCT_FIELDS}
    if item['origin']=='live_ui':
        result['observation']={'price_semantics':item['price_semantics'],'price_raw':item.get('price_raw'),
            'secondary_prices_raw':json.loads(item.get('secondary_prices_raw') or '[]'),
            'fetched_at':item['fetched_at'],'sampling_location':item.get('sampling_location'),
            'evidence_id':item['snapshot_id'],'region_basis':item['region_basis'],
            'delivery_verified':False,'only_alcohol_verified':False,'shop_identity_status':item['shop_identity_status']}
        result['observation']['price_mapping_basis']=item.get('price_mapping_basis')
    return result


def build_chengdu_report():
    snapshots=rows("SELECT * FROM search_snapshots WHERE origin='user_import' AND province='四川省' AND city IN ('成都','成都市') ORDER BY fetched_at,id")
    accepted=[];audit=[];source_metadata=[];price_rejected=[]
    for snap in snapshots:
        payload=json.loads(snap['payload_json']);source_metadata.append(payload)
        for product in payload['products']:
            from .normalizer import classify_beer
            merchant=classify_merchant(product['store']);beer=classify_beer(product['name'])
            reason='included_specialist_candidate'
            if beer!='beer':reason='not_verified_beer'
            elif not merchant['include_candidate']:reason=merchant['classification']
            audit.append({'snapshot_id':snap['id'],'name':product['name'],'store':product['store'],'decision':reason})
            if reason=='included_specialist_candidate':
                quality=screen_price(product.get('price'),product.get('original_price'),name=product['name'])
                if not quality['include']:
                    reason='price_excluded:'+','.join(quality['reasons']);audit[-1]['decision']=reason
                    price_rejected.append({**product,'snapshot_id':snap['id'],'fetched_at':payload['fetched_at'],
                                           'rejection_reasons':quality['reasons'],'price_semantics':'source_unspecified'})
            if reason=='included_specialist_candidate':
                accepted.append({**{key:product.get(key) for key in PRODUCT_FIELDS},'snapshot_id':snap['id'],
                    'fetched_at':payload['fetched_at'],'latitude':payload['latitude'],'longitude':payload['longitude'],
                    'merchant_classification':merchant['classification'],'only_alcohol_verified':False,
                    'price_semantics':'source_unspecified','region_basis':'source_declared','origin':'user_import'})
    flash_rows=rows('''SELECT o.*,c.location_label,c.region_basis,pp.original_price,pp.mapping_basis,pq.condition_text,pq.rule_version FROM flash_alcohol_observations o
        JOIN flash_city_contexts c ON c.id=o.city_context_id
        LEFT JOIN flash_price_pairs pp ON pp.observation_id=o.id
        LEFT JOIN flash_price_quality pq ON pq.observation_id=o.id WHERE c.city_code='510100'
        ORDER BY o.observed_at,o.id''')
    for item in flash_rows:
        include=item['beer_classification']=='beer' and bool(item['specialist_candidate'])
        audit.append({'snapshot_id':item['evidence_id'],'name':item['product_name_raw'],'store':item['store_name_raw'],
                      'decision':'included_specialist_candidate' if include else ('not_verified_beer' if item['beer_classification']!='beer' else item['merchant_classification'])})
        if not include:continue
        quality=screen_price(item['display_amount'],item['original_price'],item['price_semantics'],
                             (item['display_price_raw'] or '')+' '+(item['condition_text'] or ''),item['product_name_raw'])
        if item['rule_version']!=price_policy()['version']:
            quality['include']=False
            quality['reasons'].append('price_rules_not_reprocessed')
        if not quality['include']:
            audit[-1]['decision']='price_excluded:'+','.join(quality['reasons'])
            price_rejected.append({'name':item['product_name_raw'],'store':item['store_name_raw'],'price':item['display_amount'],
                'original_price':item['original_price'],'snapshot_id':item['evidence_id'],'fetched_at':item['observed_at'],
                'price_semantics':item['price_semantics'],'price_raw':item['display_price_raw'],
                'rejection_reasons':quality['reasons'],'sampling_location':item['location_label']})
            continue
        accepted.append({'name':item['product_name_raw'],'store':item['store_name_raw'],'price':item['display_amount'],
            'original_price':item['original_price'],'sales':item['sales_raw'],'delivery':item['delivery_raw'],'spu_id':None,'sku_id':None,'image':None,
            'price_mapping_basis':item['mapping_basis'],
            'snapshot_id':item['evidence_id'],'fetched_at':item['observed_at'],'latitude':None,'longitude':None,
            'city_context_id':item['city_context_id'],
            'merchant_classification':item['merchant_classification'],'only_alcohol_verified':False,
            'price_semantics':item['price_semantics'],'region_basis':item['region_basis'],'origin':'live_ui',
            'sampling_location':item['location_label'],'delivery_verified':False,'secondary_prices_raw':item['secondary_prices_json'],
            'price_raw':item['display_price_raw'],
            'shop_identity_status':'branch_id_not_exposed','sales_scope':'unknown'})
        source_metadata.append({'appid':None,'api':None,'keyword':'啤酒','latitude':None,'longitude':None,
                                'fetched_at':item['observed_at'],'module_count':None})
    pending=[]
    for item in rows('''SELECT r.*,s.shop_name_raw,s.channel_status,s.location_status FROM retail_ui_observations r
                        JOIN retail_ui_sessions s ON s.id=r.session_id WHERE r.beer_classification='beer' ORDER BY r.observed_at,r.id'''):
        merchant=classify_merchant(item['shop_name_raw'])
        if merchant['include_candidate']:
            pending.append({**item,'merchant_classification':merchant['classification'],
                            'city_verified':False,'reason':'retail_city_and_delivery_not_confirmed'})
    excluded_shops=[]
    for item in rows("SELECT DISTINCT s.id,s.name FROM shops s JOIN discoveries d ON d.shop_id=s.id JOIN locations l ON l.id=d.location_id WHERE s.origin='live_ui' AND l.city_code='510100'"):
        category=classify_merchant(item['name'])
        if not category['include_candidate']:excluded_shops.append({**item,**category})
    excluded_names={item['name'] for item in excluded_shops}
    for item in flash_rows:
        if item['specialist_candidate'] or item['store_name_raw'] in excluded_names:continue
        excluded_names.add(item['store_name_raw'])
        excluded_shops.append({'id':None,'name':item['store_name_raw'],**classify_merchant(item['store_name_raw'])})
    # Collapse identical repeated viewport cards only inside one UI city session;
    # retain every evidence/time observation in the companion CSV.
    products=[];seen_cards=set()
    for item in accepted:
        product_row={key:item[key] for key in PRODUCT_FIELDS}
        key=json.dumps([item.get('city_context_id'),product_row,item['price_semantics']],ensure_ascii=False,sort_keys=True)
        if item['origin']=='live_ui' and key in seen_cards:continue
        seen_cards.add(key);products.append(exported_product(item))
    canonical={'appid':common([s['appid'] for s in source_metadata]),'api':common([s['api'] for s in source_metadata]),
        'keyword':common([s['keyword'] for s in source_metadata]),'province':'四川省','city':'成都市',
        'latitude':common([s['latitude'] for s in source_metadata]),'longitude':common([s['longitude'] for s in source_metadata]),
        'fetched_at':common([s['fetched_at'] for s in source_metadata]),'module_count':common([s['module_count'] for s in source_metadata]),
        'product_count':len(products),'products':products}
    page_snapshots=[]
    groups={}
    for item in accepted:groups.setdefault(item['snapshot_id'],[]).append(item)
    sources={s['id']:json.loads(s['payload_json']) for s in snapshots}
    for key,items in groups.items():
        meta=sources.get(key)
        page_snapshots.append({'appid':meta['appid'] if meta else None,'api':meta['api'] if meta else None,
            'keyword':meta['keyword'] if meta else '啤酒','province':'四川省','city':'成都市',
            'latitude':items[0]['latitude'],'longitude':items[0]['longitude'],'fetched_at':items[0]['fetched_at'],
            'module_count':meta['module_count'] if meta else None,'product_count':len(items),
            'products':[exported_product(item) for item in items]})
    manifest={'generated_at':now(),'city_code':'510100','city':'成都市','scope':'alcohol_retail_candidates_and_beer',
        'coverage_complete':False,'only_alcohol_verified':False,'platform_merchant_total':None,
        'source_snapshot_count':len(snapshots),'source_product_count':sum(s['product_count'] for s in snapshots),
        'excluded_fixture_snapshots':rows("SELECT count(*) n FROM search_snapshots WHERE origin IN ('fixture','synthetic')")[0]['n'],
        'candidate_beer_observations':len(accepted),'exported_product_rows':len(products),
        'unique_platform_skus_verified':False,'unverified_retail_observations':len(pending),
        'flash_city_chain_observations':len(flash_rows),
        'ui_city_readback_points':rows("SELECT DISTINCT location_label FROM flash_city_contexts WHERE city_code='510100' ORDER BY location_label"),
        'excluded_local_merchants':len(excluded_shops),'decisions':dict(Counter(x['decision'] for x in audit)),
        'chengdu_district_count':rows("SELECT count(*) n FROM areas WHERE parent_code='510100' AND level='district'")[0]['n'],
        'district_dictionary_version':'2025-12-31 project dataset',
        'qualified_prices_created':0,'source_api_callable_verified':False,
        'price_rejected_observations':len(price_rejected),'price_quality_policy':price_policy(),
        'price_fields':{'price':'优惠或当前展示价，排除首购/前N件/多件及异常金额','original_price':'页面原价/划线价；无优惠单一价格时同值'},
        'district_sampling':rows('''SELECT a.code,a.name,count(DISTINCT c.location_label) points FROM areas a
            LEFT JOIN locations l ON l.district_code=a.code AND l.city_code='510100'
            LEFT JOIN flash_city_contexts c ON c.location_label=l.label AND c.city_code=l.city_code
            WHERE a.parent_code='510100' AND a.level='district' GROUP BY a.code,a.name ORDER BY a.code'''),
        'city_runs':rows("SELECT id,status,started_at,updated_at FROM city_collection_runs WHERE city_code='510100' ORDER BY started_at DESC LIMIT 10"),
        'limitations':['名称匹配仅识别酒类专营候选，不能证明全店只卖酒',
                      '来源声明的城市/坐标不等于全成都覆盖或原生配送确认',
                      '未核实城市的零售观测单独列出，不加入成都主表',
                      '优惠价经过业务异常筛选，但未证明所有客户均可享受同样优惠',
                      'UI可见城市地址链只证明观察范围，不等于flash原生配送确认；缺失ID/图片/容量不能补造',
                      '合并多地址/时间时公共元数据不一致则留空，逐行元数据见CSV',
                      '白酒、餐饮、混合零售及示例/fixture来源不进入主表']}
    return {'snapshot':canonical,'page_snapshots':page_snapshots,'manifest':manifest,'observations':accepted,'price_rejected':price_rejected,'pending_retail':pending,
            'excluded_merchants':excluded_shops,'filter_audit':audit}


def csv_text(items,fields):
    out=io.StringIO();writer=csv.DictWriter(out,fieldnames=fields,extrasaction='ignore');writer.writeheader()
    for item in items:
        row={}
        for key in fields:
            value=item.get(key)
            if isinstance(value,(dict,list)):value=json.dumps(value,ensure_ascii=False)
            if isinstance(value,str) and value.lstrip().startswith(('=','+','-','@','\t','\r')):value="'"+value
            row[key]=value
        writer.writerow(row)
    return '\ufeff'+out.getvalue()


def export_chengdu_report(destination:Path):
    destination.mkdir(parents=True,exist_ok=True)
    if any(destination.iterdir()):raise ValueError('report_destination_must_be_empty')
    report=build_chengdu_report()
    for name,value in [('chengdu_beer_snapshot.json',report['snapshot']),('chengdu_beer_snapshots_by_page.json',report['page_snapshots']),('coverage_manifest.json',report['manifest'])]:
        (destination/name).write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')
    files={
        'rejected_prices.csv':(report['price_rejected'],['name','store','price','original_price','price_semantics','price_raw','rejection_reasons','sampling_location','fetched_at','snapshot_id']),
        'chengdu_beer_observations.csv':(report['observations'],PRODUCT_FIELDS+['snapshot_id','city_context_id','fetched_at','latitude','longitude','merchant_classification','only_alcohol_verified','price_semantics','region_basis','origin','sampling_location','delivery_verified','secondary_prices_raw','shop_identity_status','sales_scope']),
        'unverified_retail_beer.csv':(report['pending_retail'],['shop_name_raw','product_name_raw','display_price','display_price_raw','price_semantics','secondary_prices_json','observed_at','evidence_id','channel_status','location_status','city_verified','reason']),
        'excluded_merchants.csv':(report['excluded_merchants'],['id','name','classification','basis']),
        'filter_audit.csv':(report['filter_audit'],['snapshot_id','name','store','decision'])}
    for name,(items,fields) in files.items():(destination/name).write_text(csv_text(items,fields),encoding='utf-8')
    (destination/'README.txt').write_text('成都酒类专营候选店啤酒观测报告\n本包不是全成都全量数据。\n主表来源包括用户声明为成都的快照、以及真实UI成都城市/公共地址回读链；两者在CSV的region_basis分列。\n仅按名称筛选酒类专营候选，不能证明全店只卖酒。主数据已剔除首瓶/首单/新客/前N件/多件/领券等条件价、低于1元或低于原价一折的异常金额，剔除记录见rejected_prices.csv。\nprice是优惠或当前展示价，original_price是页面原价；无优惠的单一明确价格两者相同。不会用原价替换不合格优惠价。普通价、完整规格和配送确认尚待核实。\nJSON兼容所给字段名；未暴露的appid/api/ID/图片等留空。合并不同时间/坐标时公共字段留空，CSV逐行保留真实时间。\nunverified_retail_beer.csv 未确认城市和配送地点，不得当成都已确认数据。\n空主表表示暂无满足核验范围的记录，不表示成都没有啤酒。\n完整来源与缺口见coverage_manifest.json。',encoding='utf-8')
    archive=destination.with_suffix('.zip')
    if archive.exists():raise ValueError('report_archive_already_exists')
    with ZipFile(archive,'w',ZIP_DEFLATED) as zipped:
        for path in sorted(destination.iterdir()):zipped.write(path,Path(destination.name)/path.name)
    return {'directory':str(destination.resolve()),'archive':str(archive.resolve()),**report['manifest']}
