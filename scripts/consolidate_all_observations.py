"""Prepare a loss-preserving historical product archive; never operates a device."""
import csv
import hashlib
import io
import json
import sys
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from beer_system.settings import ROOT
from beer_system.store import rows, now
from beer_system.item_transaction import HEADERS

OUT=ROOT/'result'/'all-history-20261109'
EXTRA=['region','channel','record_kind','validation_status','price_basis','variant','fetched_at',
       'city_code','district_code','district','beer_classification','observation_id','evidence_ids',
       'raw_price','raw_original_price','reason','source_files','source_metadata_json']

def clean(v):
    if v is None or v in ('','NULL','null','None'):return None
    if isinstance(v,(dict,list)):return json.dumps(v,ensure_ascii=False,sort_keys=True)
    return str(v)

def norm(v):return ''.join(str(v or '').split())

def amount(v):
    v=clean(v)
    if v is None:return ''
    try:return str(Decimal(v).normalize())
    except InvalidOperation:return v

def core(r):
    return (norm((r.get('city') or '').removesuffix('市')),norm(r.get('sampling_location')),
            norm(r.get('store')),norm(r.get('name')),
            *(amount(r.get(k)) for k in HEADERS[5:] if k!='sales'),norm(r.get('sales')))

def main():
    OUT.mkdir(parents=True,exist_ok=True)
    records={};index=defaultdict(list);inventory=[];excluded=Counter()
    def add(raw,source,kind=None,summary=False):
        d={k:clean(v) for k,v in raw.items()}
        if d.get('origin') in {'synthetic','demo','fixture','example','sample'}:
            excluded['non_real_origin']+=1;return
        if not d.get('name') or not d.get('store'):
            excluded['missing_product_or_store']+=1;return
        r={k:d.get(k) for k in HEADERS+EXTRA}
        r.update(region=d.get('region') or d.get('大区'),fetched_at=d.get('fetched_at') or d.get('observed_at'),
                 observation_id=d.get('observation_id') or d.get('snapshot_id'),
                 evidence_ids=d.get('evidence_ids') or d.get('evidence_id') or d.get('entry_evidence_id'),
                 raw_price=d.get('raw_price') or d.get('price_raw') or d.get('raw_observed_price') or d.get('display_price_raw'),
                 raw_original_price=d.get('raw_original_price') or d.get('raw_observed_original_price'),
                 record_kind=kind or d.get('record_kind') or 'historical_export_observation',
                 validation_status=d.get('validation_status') or d.get('sample_status') or d.get('price_status') or d.get('价格状态') or 'unverified_historical_observation',
                 price_basis=d.get('price_basis') or d.get('price_semantics') or d.get('价格语义') or 'source_unspecified',
                 reason=d.get('reason') or d.get('rejection_reasons') or d.get('价格审计原因'))
        signature=core(r)
        # An un-timestamped derived summary is an alias only when every core
        # field matches. Distinct dates/amounts/price meanings remain separate.
        aliases=index.get(signature,[]) if summary else []
        if aliases:
            for key in aliases:records[key]['_sources'].add(source)
            return
        identity=r['observation_id'] or '|'.join(filter(None,[r['evidence_ids'],r['fetched_at'],r['store'],r['name']]))
        key=json.dumps([identity,signature,r['price_basis'],r['variant'],r['record_kind'] if not r['observation_id'] else None],ensure_ascii=False)
        if key not in records:
            records[key]={**r,'_sources':set(),'_metadata':{}};index[signature].append(key)
        saved=records[key];saved['_sources'].add(source)
        for k,v in d.items():
            if v is not None:
                saved['_metadata'].setdefault(k,set()).add(v)
        for k,v in r.items():
            if saved.get(k) is None and v is not None:saved[k]=v

    queries={
    'flash_alcohol_observations':'''SELECT o.id observation_id,o.evidence_id,o.observed_at fetched_at,
        'live_ui' origin,'flash' channel,'四川省' province,a.name city,c.city_code,c.location_label sampling_location,
        o.store_name_raw store,o.product_name_raw name,o.display_amount price,p.original_price,o.sales_raw sales,
        o.display_price_raw price_raw,o.price_semantics,o.beer_classification,q.reasons_json rejection_reasons,
        'list_display_not_checkout_verified' validation_status
        FROM flash_alcohol_observations o JOIN flash_city_contexts c ON c.id=o.city_context_id
        LEFT JOIN areas a ON a.code=c.city_code LEFT JOIN flash_price_pairs p ON p.observation_id=o.id
        LEFT JOIN flash_price_quality q ON q.observation_id=o.id''',
    'flash_store_products':'''SELECT p.id observation_id,p.evidence_id,p.observed_at fetched_at,
        'live_ui' origin,'flash' channel,'四川省' province,a.name city,c.city_code,c.location_label sampling_location,
        s.shop_name_raw store,p.product_name_raw name,p.display_amount price,p.original_amount original_price,
        p.sales_raw sales,p.display_price_raw price_raw,p.price_semantics,p.category_raw category,
        'menu_display_not_checkout_verified' validation_status
        FROM flash_store_products p JOIN flash_store_sessions s ON s.id=p.session_id
        JOIN flash_shop_discoveries d ON d.id=s.discovery_id JOIN flash_city_contexts c ON c.id=d.city_context_id
        LEFT JOIN areas a ON a.code=c.city_code''',
    'menu_ui_observations':'''SELECT m.id observation_id,m.evidence_id,m.observed_at fetched_at,
        s.origin,s.channel,'四川省' province,a.name city,l.city_code,l.district_code,l.label sampling_location,
        s.name store,m.product_name name,m.primary_display_price price,m.primary_display_raw price_raw,
        m.price_semantics,m.sales_raw sales,m.beer_classification,'menu_display_not_checkout_verified' validation_status
        FROM menu_ui_observations m JOIN shops s ON s.id=m.shop_id JOIN locations l ON l.id=m.location_id
        LEFT JOIN areas a ON a.code=l.city_code WHERE s.origin='live_ui' ''',
    'retail_ui_observations':'''SELECT o.id observation_id,o.evidence_id,o.observed_at fetched_at,
        'live_ui' origin,s.shop_name_raw store,o.product_name_raw name,o.display_price price,
        o.display_price_raw price_raw,o.price_semantics,o.sales_raw sales,o.beer_classification,
        'channel_and_location_unverified' validation_status
        FROM retail_ui_observations o JOIN retail_ui_sessions s ON s.id=o.session_id''',
    'retail_variant_observations':'''SELECT o.id observation_id,o.evidence_id,o.observed_at fetched_at,
        'live_ui' origin,s.shop_name_raw store,o.product_name_raw name,o.display_price price,
        o.display_price_raw price_raw,o.price_semantics,o.groups_json variant,
        'channel_and_location_unverified' validation_status
        FROM retail_variant_observations o JOIN retail_ui_sessions s ON s.id=o.session_id'''}
    for table,query in queries.items():
        data=rows(query)
        for row in data:add(row,'data/beer.db#'+table,kind=table)
        inventory.append({'source':'data/beer.db#'+table,'input_rows':len(data)})

    # Immutable direct checks preserve actual independent times and failures.
    for path in sorted((ROOT/'result').rglob('direct_buy_default/products/*/state.json')):
        state=json.loads(path.read_text(encoding='utf-8'));region_run=path.parents[3]/'run.json'
        region=json.loads(region_run.read_text(encoding='utf-8')).get('region') if region_run.exists() else None
        for i,check in enumerate(state.get('checks',[])):
            quote=check.get('quote') or {};evidence=check.get('entry_evidence_id')
            meta_path=ROOT/'data/captures'/f'{evidence}.json'
            meta=json.loads(meta_path.read_text(encoding='utf-8')) if meta_path.exists() else {}
            raw={**state['identity'],**quote.get('amounts',{}),'region':region,'channel':'flash','origin':'live_ui',
                 'observation_id':f'direct:{evidence}:{i}','evidence_ids':' | '.join(quote.get('evidence_ids') or [evidence]),
                 'fetched_at':meta.get('observed_at'),'price_basis':'default_direct_buy_checkout_goods_only',
                 'variant':check.get('default_options'),'validation_status':'independent_valid_check' if check.get('normalized_amounts') else 'incomplete_or_invalid_check',
                 'reason':check.get('validation_error') or check.get('reason'),'product_current_status':state['status']}
            add(raw,str(path.relative_to(ROOT)),kind='direct_buy_independent_check')
        if state.get('record'):
            add({**state['record'],'region':region,'validation_status':state['status'],
                 'price_basis':'default_direct_buy_checkout_goods_only','channel':'flash'},
                 str(path.relative_to(ROOT)),kind='direct_buy_product_result')

    for path in sorted((ROOT/'result').rglob('current_item.json')):
        state=json.loads(path.read_text(encoding='utf-8'))
        quote=state.get('quote') or state.get('candidate_quote')
        if quote:
            add({**state.get('identity',{}),**quote,'validation_status':state['status'],
                 'observation_id':'cart:'+str(path.relative_to(ROOT)),'price_basis':'historical_cart_checkout_goods_only'},
                str(path.relative_to(ROOT)),kind='historical_cart_transaction')

    files=sorted((ROOT/'data/exports').rglob('*.csv'))+sorted(p for p in (ROOT/'result').rglob('*.csv') if OUT not in p.parents)
    for path in files:
        source=str(path.relative_to(ROOT))
        try:text=path.read_text(encoding='utf-8-sig')
        except UnicodeDecodeError:text=path.read_text(encoding='gb18030')
        with io.StringIO(text,newline='') as f:
            try:
                reader=csv.DictReader(f);fields=reader.fieldnames or []
                name_key=next((k for k in ('name','product_name','product_name_raw') if k in fields),None)
                store_key=next((k for k in ('store','shop_name','shop_name_raw') if k in fields),None)
                price_key=next((k for k in ('price','display_price','primary_display_price') if k in fields),None)
                if not (name_key and store_key and price_key):continue
                count=0
                for row in reader:
                    count+=1
                    row.update(name=row.get(name_key),store=row.get(store_key),price=row.get(price_key))
                    if 'observed_at' in row:row.setdefault('fetched_at',row['observed_at'])
                    if 'location_label' in row:row.setdefault('sampling_location',row['location_label'])
                    if 'sales_raw' in row:row.setdefault('sales',row['sales_raw'])
                    if 'primary_display_raw' in row:row.setdefault('price_raw',row['primary_display_raw'])
                    add(row,source,summary=not any(row.get(k) for k in ('observation_id','snapshot_id','fetched_at','observed_at')))
                inventory.append({'source':source,'input_rows':count,'sha256':hashlib.sha256(path.read_bytes()).hexdigest()})
            except UnicodeDecodeError:
                # Provided store master is input, not collected product data.
                if name_key and store_key and price_key:raise
    output=[]
    for r in records.values():
        r['source_files']=' | '.join(sorted(r.pop('_sources')))
        r['source_metadata_json']=json.dumps({k:sorted(v) for k,v in sorted(r.pop('_metadata').items())},ensure_ascii=False,separators=(',',':'))
        output.append({k:r.get(k) or 'NULL' for k in HEADERS+EXTRA})
    output.sort(key=lambda r:(r['city'],r['store'],r['name'],r['fetched_at'],r['record_kind']))
    payload={'headers':HEADERS+EXTRA,'rows':[[r[k] for k in HEADERS+EXTRA] for r in output]}
    (OUT/'consolidated_data.json').write_text(json.dumps(payload,ensure_ascii=False),encoding='utf-8')
    report={'created_at':now(),'rows':len(output),'sources':inventory,'excluded':dict(excluded),
        'record_kinds':dict(Counter(r['record_kind'] for r in output)),
        'note':'Historical observations, checks and results, not unique products. Display prices and checkout prices remain labelled; rejected/incomplete rows retained. Same observations repeated in exports deduplicated; differing price versions retained. No demo, fixture, credential, raw page or source store-master import.'}
    (OUT/'汇总清单.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k!='sources'},ensure_ascii=False))

if __name__=='__main__':
    if hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(encoding='utf-8')
    main()
