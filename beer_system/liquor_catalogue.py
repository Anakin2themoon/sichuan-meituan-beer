"""All observed products at specialist-shop candidates across Sichuan.

These are evidence observations, never a proven census or unique platform SKUs.
"""
import csv
import json
from datetime import datetime
from collections import Counter
from pathlib import Path
from .store import rows,now
from .merchant_focus import classify_merchant
from .normalizer import classify_beer
from .price_quality import screen_price,policy

FIELDS=['province','city_code','city','district_code','district','sampling_location','channel',
        'store','name','category','price','original_price','beer_classification','sales','delivery',
        'spu_id','sku_id','image','fetched_at','origin','region_basis','price_semantics',
        'price_raw','price_mapping_basis','evidence_id','observation_id','merchant_classification','rejection_reasons','price_status','city_context_id',
        'source_review_status','source_review_reasons']


def region_capture_reviews():
    from .evidence import read_capture,ROOT as evidence_root
    contexts=rows('''SELECT c.id,c.region_basis,e.xml_path main_path,f.xml_path flash_path,
        n.confirmation_id native_confirmation_id,h.xml_path food_path,p.xml_path poi_path
        FROM flash_city_contexts c LEFT JOIN evidence e ON e.id=c.main_evidence_id
        JOIN evidence f ON f.id=c.flash_evidence_id LEFT JOIN flash_food_city_proofs n ON n.context_id=c.id
        LEFT JOIN flash_native_city_proofs legacy ON legacy.context_id=c.id
        LEFT JOIN location_channel_confirmations lc ON lc.id=COALESCE(n.confirmation_id,legacy.confirmation_id)
        LEFT JOIN evidence h ON h.id=lc.evidence_id LEFT JOIN evidence p ON p.id=lc.poi_evidence_id''')
    result={}
    for context in contexts:
        reasons=[]
        native=context['region_basis']=='native_food_flash_address_chain'
        if native and not context['native_confirmation_id']:reasons.append('native_food_proof_missing')
        parts=['flash'] if native else ['main','flash']
        if native or context['food_path']:parts+=['food','poi']
        for part in parts:
            if not context[part+'_path']:
                reasons.append(part+':capture_file_missing');continue
            try:read_capture(evidence_root/context[part+'_path'])
            except FileNotFoundError:reasons.append(part+':capture_file_missing')
            except ValueError as error:
                reason=str(error) if str(error) in {'blocked_capture','capture_sha256_mismatch','capture_screenshot_sha256_mismatch'} else 'capture_validation_failed'
                reasons.append(part+':'+reason)
        result[context['id']]='|'.join(reasons)
    return result


def latest_observed_products(items):
    """Name-based viewing index; retained observations remain the source of truth.

    Keep conflicting observations tied at the latest instant. Unknown variants
    cannot be deduplicated into verified platform SKUs.
    """
    grouped={}
    for item in items:
        key=tuple(item.get(k) or '' for k in ('city_code','sampling_location','channel','store'))+(item.get('sku_id') or item['name'],)
        instant=datetime.fromisoformat(item['fetched_at'])
        if key not in grouped or instant>grouped[key][0]:grouped[key]=(instant,[item])
        elif instant==grouped[key][0]:
            fields=('name','category','price','original_price','price_status','rejection_reasons','source_review_status','source_review_reasons')
            signature=tuple(item.get(k) for k in fields)
            if all(signature!=tuple(p.get(k) for k in fields) for p in grouped[key][1]):
                grouped[key][1].append(item)
    return [item for key in sorted(grouped) for item in grouped[key][1]]


def build_liquor_catalogue():
    from .flash_store_menu import is_store_product_name
    accepted=[];rejected=[];merchant_review=[];clipped_menu_rows=0;source_reviews=region_capture_reviews()
    cities=rows("SELECT code,name FROM areas WHERE parent_code='510000' AND level='city' ORDER BY code")
    city_names={alias:c for c in cities for alias in (c['name'],c['name'].removesuffix('市'))}
    def add(item,condition='',rule_version=None,require_review=False,merchant_allowed=True):
        context_id=item.get('city_context_id')
        reasons=source_reviews.get(context_id,'region_context_missing') if context_id else ''
        item['source_review_status']=('review_required' if reasons else 'no_block_detected_in_region_captures' if context_id else 'source_declared_region')
        item['source_review_reasons']=reasons
        quality=screen_price(item['price'],item['original_price'],item['price_semantics'],
                             (item.get('price_raw') or '')+' '+condition,item['name'])
        if require_review and rule_version!=policy()['version']:
            quality['include']=False;quality['reasons'].append('price_rules_not_reprocessed')
        item['rejection_reasons']='|'.join(quality['reasons'])
        item['price_status']=('merchant_review' if not merchant_allowed else
            'observed_price_passed_rules' if quality['include'] else 'excluded_see_price_audit')
        if not merchant_allowed:
            item['rejection_reasons']='merchant_not_confirmed_specialist|'+item['rejection_reasons']
            merchant_review.append(item);return
        (accepted if quality['include'] else rejected).append(item)
    for r in rows('''SELECT o.*,c.city_code,c.location_label,c.region_basis,a.name city,
        l.district_code,d.name district,pp.original_price,pp.mapping_basis,pq.condition_text,pq.rule_version
        FROM flash_alcohol_observations o JOIN flash_city_contexts c ON c.id=o.city_context_id
        JOIN areas a ON a.code=c.city_code
        LEFT JOIN locations l ON l.city_code=c.city_code AND l.label=c.location_label AND l.source='live_ui'
        LEFT JOIN areas d ON d.code=l.district_code
        LEFT JOIN flash_price_pairs pp ON pp.observation_id=o.id
        LEFT JOIN flash_price_quality pq ON pq.observation_id=o.id
        ORDER BY c.city_code,o.observed_at,o.id'''):
        add({'province':'四川省','city_code':r['city_code'],'city':r['city'],'channel':'flash',
             'district_code':r['district_code'],'district':r['district'],'sampling_location':r['location_label'],
             'store':r['store_name_raw'],'name':r['product_name_raw'],'price':r['display_amount'],
             'original_price':r['original_price'],'beer_classification':r['beer_classification'],
             'sales':r['sales_raw'],'delivery':r['delivery_raw'],'spu_id':None,'sku_id':None,'image':None,
             'fetched_at':r['observed_at'],'origin':'live_ui','region_basis':r['region_basis'],
             'price_semantics':r['price_semantics'],'price_raw':r['display_price_raw'],
             'price_mapping_basis':r['mapping_basis'],'evidence_id':r['evidence_id'],'observation_id':r['id'],
             'merchant_classification':r['merchant_classification'],'city_context_id':r['city_context_id']},
            r['condition_text'] or '',r['rule_version'],True,bool(r['specialist_candidate']))
    for r in rows('''SELECT p.*,s.shop_name_raw,d.merchant_classification,c.city_code,c.location_label,c.region_basis,
        a.name city,l.district_code,da.name district,d.city_context_id FROM flash_store_products p
        JOIN flash_store_sessions s ON s.id=p.session_id JOIN flash_shop_discoveries d ON d.id=s.discovery_id
        JOIN flash_city_contexts c ON c.id=d.city_context_id JOIN areas a ON a.code=c.city_code
        LEFT JOIN locations l ON l.city_code=c.city_code AND l.label=c.location_label AND l.source='live_ui'
        LEFT JOIN areas da ON da.code=l.district_code ORDER BY p.observed_at,p.id'''):
        if not is_store_product_name(r['product_name_raw']):clipped_menu_rows+=1;continue
        add({'province':'四川省','city_code':r['city_code'],'city':r['city'],'channel':'flash',
            'district_code':r['district_code'],'district':r['district'],'sampling_location':r['location_label'],
            'store':r['shop_name_raw'],'name':r['product_name_raw'],'category':r['category_raw'],
            'price':r['display_amount'],'original_price':r['original_amount'],
            'beer_classification':classify_beer(r['product_name_raw']),'sales':r['sales_raw'],'delivery':None,
            'spu_id':None,'sku_id':None,'image':None,'fetched_at':r['observed_at'],'origin':'live_ui',
            'region_basis':r['region_basis'],'price_semantics':r['price_semantics'],
            'price_raw':r['display_price_raw'],'price_mapping_basis':'native_price_regions_visual_labels_unreviewed',
            'evidence_id':r['evidence_id'],'observation_id':r['id'],'merchant_classification':r['merchant_classification'],
            'city_context_id':r['city_context_id']})
    for r in rows("SELECT * FROM search_snapshots WHERE origin='user_import' AND province='四川省' ORDER BY fetched_at,id"):
        payload=json.loads(r['payload_json']);city=city_names.get(payload['city'])
        if not city:continue
        for index,p in enumerate(payload['products']):
            merchant=classify_merchant(p['store'])
            add({**p,'province':'四川省','city_code':city['code'],'city':city['name'],'channel':None,
                 'district_code':None,'district':None,'sampling_location':None,
                 'beer_classification':classify_beer(p['name']),'fetched_at':payload['fetched_at'],
                 'origin':'user_import','region_basis':'source_declared','price_semantics':'source_unspecified',
                 'price_raw':None,'price_mapping_basis':'source_declared','evidence_id':r['id'],
                 'observation_id':r['id']+':'+str(index),'merchant_classification':merchant['classification']},
                merchant_allowed=merchant['include_candidate'])
    counts=Counter(p['city_code'] for p in accepted)
    all_counts=Counter(p['city_code'] for p in accepted+rejected+merchant_review)
    review_counts=Counter(p['city_code'] for p in merchant_review)
    return {'products':accepted,'rejected_prices':rejected,'merchant_review':merchant_review,'manifest':{
        'generated_at':now(),'scope':'all_observed_products_at_alcohol_retail_candidates',
        'coverage_complete':False,'all_merchants_verified':False,'all_store_products_verified':False,
        'platform_skus_verified':False,'shop_labels_are_verified_branches':False,
        'accepted_observations':len(accepted),'rejected_observations':len(rejected),
        'price_rule_passed_observations_requiring_region_review':sum(p['source_review_status']=='review_required' for p in accepted),
        'observations_requiring_region_review':sum(p['source_review_status']=='review_required' for p in accepted+rejected+merchant_review),
        'source_review_notice':'Price-rule acceptance does not certify source access or complete region verification; review source_review_status and source_review_reasons. Raw historical observations are retained.',
        'merchant_review_observations':len(merchant_review),
        'clipped_menu_rows_excluded':clipped_menu_rows,
        'price_policy':policy(),'cities':[{**c,'accepted_observations':counts[c['code']],
            'observations':all_counts[c['code']],'merchant_review_observations':review_counts[c['code']],
            'coverage_complete':False} for c in cities],
        'limitations':['商品来自可见目录和授权导入；没有全平台商户总底册',
            '酒铺名称仅为候选分类，未证明只卖酒；缺失平台ID不生成伪ID',
            '采样点地址回读不等于闪购原生配送确认；相同卡片的多次观测保留时间与证据',
            '没有逐店菜单分类及全部规格核验，不能将本CSV称为全四川全量']}}


def export_liquor_catalogue(destination:Path):
    if destination.exists() and (not destination.is_dir() or any(destination.iterdir())):
        raise ValueError('catalogue_directory_must_be_empty')
    report=build_liquor_catalogue();destination.mkdir(parents=True,exist_ok=True)
    # Keep known goods whose promotional amount was rejected in a complete
    # observed-goods listing, without putting the bad amount in a price column.
    all_goods=[{**p,'price_status':'observed_price_passed_rules'} for p in report['products']]
    for p in report['rejected_prices']:
        item={**p,'price':None,'price_raw':None,'price_status':'excluded_see_price_audit'}
        if 'original_below_discount_price' in p['rejection_reasons']:item['original_price']=None
        all_goods.append(item)
    latest=latest_observed_products(all_goods)
    for name,items in [('sichuan_liquor_products.csv',report['products']),('rejected_prices.csv',report['rejected_prices']),
                       ('merchant_review.csv',report['merchant_review']),('all_observed_liquor_products.csv',all_goods),
                       ('latest_observed_products.csv',latest)]:
        with (destination/name).open('w',encoding='utf-8-sig',newline='') as handle:
            writer=csv.DictWriter(handle,fieldnames=FIELDS,extrasaction='ignore');writer.writeheader();writer.writerows(items)
    report['manifest']['all_observed_goods_rows']=len(all_goods)
    report['manifest']['latest_observed_product_rows']=len(latest)
    report['manifest']['latest_product_identity_basis']='city, point, channel, displayed store name, exposed SKU or exact product title; unknown variants remain unverified; latest price is never filled from older observations'
    report['manifest']['all_observed_goods_price_policy']='Excluded price and price_raw are blank; raw amount and reason remain in rejected_prices.csv'
    proofs=rows('''SELECT c.id city_context_id,c.city_code,c.location_label,c.observed_at,
        c.main_evidence_id,c.flash_evidence_id,c.delivery_verified,
        COALESCE(p.basis,CASE WHEN n.confirmation_id IS NOT NULL THEN 'native_food_confirmation_and_flash_same_public_point'
                 ELSE 'main_city_and_flash_public_point' END) city_proof_basis,
        COALESCE(n.confirmation_id,p.confirmation_id) native_food_confirmation_id,lc.evidence_id native_food_home_evidence_id,
        lc.poi_evidence_id native_food_poi_evidence_id
        FROM flash_city_contexts c LEFT JOIN flash_native_city_proofs p ON p.context_id=c.id
        LEFT JOIN flash_food_city_proofs n ON n.context_id=c.id
        LEFT JOIN location_channel_confirmations lc ON lc.id=COALESCE(n.confirmation_id,p.confirmation_id) ORDER BY c.observed_at,c.id''')
    with (destination/'region_proofs.csv').open('w',encoding='utf-8-sig',newline='') as handle:
        fields=['city_context_id','city_code','location_label','observed_at','main_evidence_id','flash_evidence_id',
                'delivery_verified','city_proof_basis','native_food_confirmation_id','native_food_home_evidence_id','native_food_poi_evidence_id']
        writer=csv.DictWriter(handle,fieldnames=fields);writer.writeheader();writer.writerows(proofs)
    report['manifest']['native_food_city_proof_contexts']=sum(bool(p['native_food_confirmation_id']) for p in proofs)
    navigation=rows('SELECT * FROM flash_search_navigation_proofs ORDER BY observed_at,context_id,query')
    with (destination/'search_navigation_proofs.csv').open('w',encoding='utf-8-sig',newline='') as handle:
        fields=['context_id','query','origin_evidence_id','search_evidence_id','displayed_location','observed_at']
        writer=csv.DictWriter(handle,fieldnames=fields);writer.writeheader();writer.writerows(navigation)
    report['manifest']['search_navigation_proof_count']=len(navigation)
    shops=rows('''SELECT a.name city,c.city_code,c.location_label sampling_location,d.shop_name_raw store,
        d.shop_sales_raw,d.delivery_raw,d.minimum_order_raw,d.merchant_classification,d.specialist_candidate,
        d.observed_at fetched_at,d.evidence_id FROM flash_shop_discoveries d
        JOIN flash_city_contexts c ON c.id=d.city_context_id JOIN areas a ON a.code=c.city_code
        ORDER BY c.city_code,d.observed_at,d.id''')
    with (destination/'observed_shops.csv').open('w',encoding='utf-8-sig',newline='') as handle:
        shop_fields=['city','city_code','sampling_location','store','shop_sales_raw','delivery_raw',
            'minimum_order_raw','merchant_classification','specialist_candidate','fetched_at','evidence_id']
        writer=csv.DictWriter(handle,fieldnames=shop_fields);writer.writeheader();writer.writerows(shops)
    report['manifest']['observed_search_shop_cards']=len(shops)
    backlog=rows('''SELECT a.name city,c.city_code,c.location_label sampling_location,d.shop_name_raw store,
        count(DISTINCT s.id) menu_sessions,count(DISTINCT cat.category_raw) exposed_category_count,
        max(CASE WHEN s.all_categories_verified=1 AND s.all_variants_verified=1 AND s.status='complete' THEN 1 ELSE 0 END) completed
        FROM flash_shop_discoveries d JOIN flash_city_contexts c ON c.id=d.city_context_id
        JOIN areas a ON a.code=c.city_code LEFT JOIN flash_store_sessions s ON s.discovery_id=d.id
        LEFT JOIN flash_store_categories cat ON cat.session_id=s.id WHERE d.specialist_candidate=1
        GROUP BY c.city_code,c.location_label,d.shop_name_raw ORDER BY c.city_code,d.shop_name_raw''')
    names_by_shop:dict[tuple[str,str|None,str],set[str]]={}
    for product in all_goods:
        key=(product['city_code'],product.get('sampling_location'),product['store'])
        names_by_shop.setdefault(key,set()).add(product['name'])
    for item in backlog:
        item['status']='complete' if item.pop('completed') else 'partial' if item['menu_sessions'] else 'pending_menu'
        item['identity_basis']='displayed_name_and_sampling_point_not_platform_shop_id'
        item['observed_name_count']=len(names_by_shop.get((item['city_code'],item['sampling_location'],item['store']),()))
    with (destination/'shop_menu_backlog.csv').open('w',encoding='utf-8-sig',newline='') as handle:
        fields=['city','city_code','sampling_location','store','status','menu_sessions','exposed_category_count','observed_name_count','identity_basis']
        writer=csv.DictWriter(handle,fieldnames=fields);writer.writeheader();writer.writerows(backlog)
    report['manifest']['menu_target_labels']=len(backlog)
    report['manifest']['menu_targets_incomplete']=sum(item['status']!='complete' for item in backlog)
    from .platform_beer import export_platform_beer
    report['manifest']['platform_beer']=export_platform_beer(destination,report)
    (destination/'coverage_manifest.json').write_text(json.dumps(report['manifest'],ensure_ascii=False,indent=2),encoding='utf-8')
    return {'directory':str(destination.resolve()),**report['manifest']}
