"""Beer observations across observed merchant types and implemented channels."""
import csv
import json
from pathlib import Path
from .normalizer import classify_beer,money,get_packaging,unit_500ml
from .merchant_focus import merchant_priority,beer_scope_policy
from .price_quality import screen_price
from .store import rows,now


def export_platform_beer(destination:Path,report=None):
    from .liquor_catalogue import build_liquor_catalogue,FIELDS,latest_observed_products
    from .evidence import read_capture,ROOT as evidence_root
    if report is None:report=build_liquor_catalogue()
    destination.mkdir(parents=True,exist_ok=True)
    candidates=[dict(p) for group in ('products','rejected_prices','merchant_review') for p in report[group]]
    cache={}
    for r in rows('''SELECT m.*,s.name store,l.city_code,l.district_code,l.label sampling_location,a.name city,d.name district,
        e.xml_path menu_path,c.xml_path context_path
        FROM menu_ui_observations m JOIN shops s ON s.id=m.shop_id JOIN locations l ON l.id=m.location_id
        JOIN areas a ON a.code=l.city_code AND a.parent_code='510000' LEFT JOIN areas d ON d.code=l.district_code
        JOIN evidence e ON e.id=m.evidence_id JOIN evidence c ON c.id=m.context_evidence_id
        WHERE s.channel='food' AND s.origin='live_ui' AND l.source='live_ui' AND e.source='live_ui' AND c.source='live_ui' '''):
        if classify_beer(r['product_name']) not in ('beer','review'):continue
        errors=[]
        for key in ('menu_path','context_path'):
            path=r[key]
            if path not in cache:
                try:read_capture(evidence_root/path);cache[path]=''
                except (ValueError,FileNotFoundError):cache[path]='food_source_capture_requires_review'
            if cache[path]:errors.append(cache[path])
        secondary=json.loads(r['secondary_prices_json'])
        original=money(secondary[0]) if len(secondary)==1 and isinstance(secondary[0],str) else None
        candidates.append({'province':'四川省','city_code':r['city_code'],'city':r['city'],'district_code':r['district_code'],
            'district':r['district'],'sampling_location':r['sampling_location'],'channel':'food','store':r['store'],
            'name':r['product_name'],'price':r['primary_display_price'],'original_price':original,'price_raw':r['primary_display_raw'],
            'price_semantics':r['price_semantics'],'price_mapping_basis':'food_visible_card_unqualified',
            'sales':r['sales_raw'],'fetched_at':r['observed_at'],'origin':'live_ui','region_basis':'food_location_and_store_entry',
            'evidence_id':r['evidence_id'],'observation_id':r['id'],'spu_id':None,'sku_id':None,'image':None,
            'source_review_status':'review_required' if errors else 'no_block_detected_in_food_source_captures',
            'source_review_reasons':'|'.join(sorted(set(errors)))})
    accepted=[];audit=[];goods=[];ambiguous=[];bundles=[]
    for p in candidates:
        classification=classify_beer(p['name'])
        if classification=='review':ambiguous.append(p);continue
        if classification!='beer':continue
        strong=any(t.casefold() in p['name'].casefold() for t in ('啤酒','白啤','黑啤','黄啤','鲜啤','扎啤','生啤','IPA','拉格','世涛'))
        if not strong and any(t in p['name'] for t in ('葡萄酒','果酒','鸡尾酒','威士忌','伏特加','清酒','露酒')):
            ambiguous.append(p);continue
        p['beer_classification']='beer';priority,kind=merchant_priority(p['store'])
        p['merchant_focus_classification']=p.get('merchant_classification');p['merchant_classification']=kind;p['merchant_priority']=priority
        volume,pack,bundle=get_packaging(p['name']);p.update(volume_ml=volume,pack_count=pack,is_bundle=bundle)
        quality=screen_price(p.get('price'),p.get('original_price'),p.get('price_semantics'),p.get('price_raw'),p['name'])
        if p['channel']=='food':quality['reasons'].append('food_menu_display_requires_price_review')
        mixed_bundle=bundle and any(t in p['name'] for t in ('烧烤','火锅','肉串','炸鸡','小龙虾','披萨','汉堡'))
        if mixed_bundle:quality['reasons'].append('mixed_food_bundle_not_beer_unit_price')
        p['offer_type']='mixed_food_bundle' if mixed_bundle else 'food_menu_beer_item' if p['channel']=='food' else 'retail_beer_pack'
        p['rejection_reasons']='|'.join(dict.fromkeys(quality['reasons']))
        p['price_status']='excluded_see_price_audit' if quality['reasons'] else 'observed_price_passed_rules'
        if mixed_bundle:bundles.append(p);continue
        if quality['reasons']:
            audit.append(p);item={**p,'price':None,'price_raw':None,'unit_price_500ml':None}
            if 'original_below_discount_price' in quality['reasons']:item['original_price']=None
            goods.append(item)
        else:
            p['unit_price_500ml']=unit_500ml(p['price'],volume,pack,bundle);accepted.append(p);goods.append(p)
    fields=FIELDS+['merchant_focus_classification','merchant_priority','volume_ml','pack_count','is_bundle','unit_price_500ml','offer_type']
    outputs={'all_platform_beer_observations.csv':goods,'latest_platform_beer.csv':latest_observed_products(goods),
             'platform_beer_price_audit.csv':audit,'beer_identity_review.csv':ambiguous,'beer_mixed_bundle_review.csv':bundles}
    for filename,items in outputs.items():
        path=destination/filename
        if path.exists():raise ValueError('platform_beer_export_file_already_exists')
        with path.open('w',encoding='utf-8-sig',newline='') as handle:
            writer=csv.DictWriter(handle,fieldnames=fields,extrasaction='ignore');writer.writeheader();writer.writerows(items)
    manifest={'generated_at':now(),'requested_scope':'all_normally_accessible_meituan_beer',
        'policy':beer_scope_policy(),'observations':len(goods),'latest_rows':len(outputs['latest_platform_beer.csv']),
        'price_rule_passes':len(accepted),'price_review_rows':len(audit),'mixed_bundle_review_rows':len(bundles),
        'identity_review_rows':len(ambiguous),'observed_channels':sorted({p['channel'] for p in goods}),
        'source_review_required_rows':sum(p.get('source_review_status')=='review_required' for p in goods),
        'search_is_exhaustive':False,'all_platform_coverage_verified':False,'all_merchants_verified':False,'all_skus_verified':False,
        'price_note':'Conditional prices stay in audit; bundles are not converted to single-beer prices; price-rule passes are not source certification.'}
    (destination/'beer_scope_manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    return {'directory':str(destination.resolve()),**manifest}
