"""Read-only fresh-run checkpoints while a live UI worker owns the device.

Never navigates the app, changes its gate, or rewrites the worker's own files.
Discovery observations are separate from exact-workbook-branch menu results.
"""
import argparse
import csv
import json
import shutil
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from .coverage_plan import normalized
from .platform_beer import export_platform_beer
from .promotion_export import promotion_summary, decimal_amount, DETAIL_FIELDS, BACKLOG_FIELDS
from .price_quality import screen_price
from .region_collection import PRODUCT_FIELDS, load_targets, write_csv
from .store import now
from .settings import ROOT

STAT_FIELDS = ['province', 'city', 'sampling_location', 'channel', 'store', 'name',
               'observation_count', 'original_price_count', 'price_count', 'paired_price_count',
               'original_price_min', 'original_price_max', 'original_price_mean',
               'price_min', 'price_max', 'price_mean', 'paired_discount_mean', 'first_seen', 'last_seen']


def price_statistics(observations):
    """Compare identical displayed packs within a point/channel, never across products.

    Counts describe observations, not independent sales or verified SKU counts.
    Original-price and sale-price means have explicit separate denominators;
    discount means use only paired observations and never subtract those means.
    """
    groups = defaultdict(list)
    identity = STAT_FIELDS[:6]
    for row in observations:
        groups[tuple(row.get(k) for k in identity)].append(row)
    result = []
    for key, rows in groups.items():
        entry = dict(zip(identity, key))
        original = [decimal_amount(r.get('original_price')) for r in rows]
        prices = [decimal_amount(r.get('price')) for r in rows]
        pairs = [(o, p) for o, p in zip(original, prices) if o is not None and p is not None]
        original = [o for o in original if o is not None]
        prices = [p for p in prices if p is not None]
        entry.update(observation_count=len(rows), original_price_count=len(original), price_count=len(prices),
                     paired_price_count=len(pairs),
                     paired_discount_mean=format(sum(o-p for o,p in pairs)/len(pairs), '.2f') if pairs else None,
                     first_seen=min(r['fetched_at'] for r in rows), last_seen=max(r['fetched_at'] for r in rows))
        for field, values in [('original_price', original), ('price', prices)]:
            entry[field+'_min'] = format(min(values), '.2f') if values else None
            entry[field+'_max'] = format(max(values), '.2f') if values else None
            entry[field+'_mean'] = format(sum(values)/len(values), '.2f') if values else None
        result.append(entry)
    return result


def fresh_observations(records, started_at):
    start = datetime.fromisoformat(started_at)
    return [r for r in records if r.get('origin') == 'live_ui' and r.get('fetched_at')
            and datetime.fromisoformat(r['fetched_at']) >= start]


def publish_snapshot(destination, directory, summary):
    """Opt-in stable filenames; leave the device worker's own checkpoint untouched."""
    directory=Path(directory).resolve()
    root=(ROOT/'result').resolve()
    if directory==root or root not in directory.parents:
        raise ValueError('published_data_must_remain_under_project_result')
    outputs={'本批次发现啤酒_含未匹配底册.csv':'全川啤酒观测.csv',
             '本批次合格发现价格.csv':'普通展示报价.csv',
             '本批次合格价格观测.csv':'普通展示报价_逐观测审计.csv',
             '本批次发现审计.csv':'全川啤酒观测审计.csv',
             '本批次底册同名候选商品.csv':'底册同名候选商品.csv',
             '本批次底册同名候选审计.csv':'底册同名候选审计.csv',
             '本批次原始价格审计.csv':'原始价格审计.csv',
             '本批次优惠规则明细.csv':'优惠规则明细.csv',
             '本批次优惠字段缺口.csv':'优惠字段缺口.csv',
             '原价与普通优惠价统计.csv':'原价与普通优惠价统计.csv'}
    for source,target in outputs.items():
        temporary=directory/(target+'.'+uuid4().hex+'.tmp')
        shutil.copyfile(destination/source,temporary)
        temporary.replace(directory/target)
    temporary=directory/('最新数据说明.'+uuid4().hex+'.tmp')
    temporary.write_text(json.dumps(dict(snapshot_directory=str(destination.resolve()),**summary),
                                   ensure_ascii=False,indent=2),encoding='utf-8')
    temporary.replace(directory/'最新数据说明.json')


def checkpoint(directory, workbook, *, publish_root=False):
    directory = Path(directory)
    run = json.loads((directory/'run.json').read_text(encoding='utf-8'))
    targets = load_targets(workbook)
    if targets[0]['source_sha256'] != run['config']['source_sha256']:
        raise ValueError('snapshot_workbook_hash_changed')
    source = defaultdict(list)
    for t in targets:
        source[(t['city_code'], normalized(t['store']))].append(t)
    destination = directory/'进度快照'/f'{datetime.now():%Y%m%d-%H%M%S}-{uuid4().hex[:6]}'
    export_platform_beer(destination/'raw-source-snapshot')
    with (destination/'raw-source-snapshot'/'all_platform_beer_observations.csv').open(encoding='utf-8-sig', newline='') as f:
        observed = fresh_observations(csv.DictReader(f), run['started_at'])
    raw_audit=[]
    raw_audit_path=destination/'raw-source-snapshot'/'platform_beer_price_audit.csv'
    if raw_audit_path.exists():
        with raw_audit_path.open(encoding='utf-8-sig',newline='') as f:
            raw_audit=fresh_observations(csv.DictReader(f),run['started_at'])
    raw_by_id={r['observation_id']:r for r in raw_audit if r.get('observation_id')}
    for row in observed:
        # Upstream numeric passes with unresolved image labels still need a review ledger.
        if not row.get('observation_id'):
            raw_audit.append(dict(row))
        elif row['observation_id'] not in raw_by_id:
            item=dict(row);raw_audit.append(item);raw_by_id[row['observation_id']]=item
    review_file=directory/'price_visual_reviews.json'
    if review_file.exists():
        from .visual_price_review import apply_reviews
        reviews=json.loads(review_file.read_text(encoding='utf-8'))['reviews']
        observed,raw_audit=apply_reviews(observed,raw_audit,reviews)
    audit, overview, cache = [], {}, {}
    promotion_details,promotion_pending=[],[]
    for raw in observed:
        row = dict(raw)
        matches = source.get((row.get('city_code'), normalized(row.get('store', ''))), [])
        row['source_target_ids'] = '|'.join(t['target_id'] for t in matches)
        row['registry_match_status'] = 'exact_city_name_candidate' if matches else 'not_matched_to_workbook'
        row['target_id'] = matches[0]['target_id'] if len(matches) == 1 else ''
        source_price=raw_by_id.get(row.get('observation_id'),raw)
        row['raw_observed_price'] = source_price.get('price')
        row['raw_observed_original_price'] = source_price.get('original_price')
        row['raw_display_price'] = source_price.get('price_raw')
        trusted = row.get('source_review_status') in {
            'no_block_detected_in_region_captures', 'no_block_detected_in_food_source_captures'}
        valid = (trusted and row.get('price_status') == 'observed_price_passed_rules'
                 and row.get('price_semantics') not in {'', 'unresolved', 'source_unspecified'}
                 and 'unverified' not in row.get('price_semantics', ''))
        valid = valid and screen_price(row.get('price'), row.get('original_price'),
            row.get('price_semantics', ''), row.get('price_raw', ''), row.get('name', ''))['include']
        if not valid:
            row['price'] = None
        if not trusted:
            row['original_price'] = None
        summary, details, pending = promotion_summary(row, cache)
        promotion_details.extend(details);promotion_pending.extend(pending)
        row.update(summary)
        audit.append(row)
        # Channel stays in the key and audit even though public contract is 12 columns.
        key = (row.get('city_code'), row.get('sampling_location'), row.get('channel'), row.get('store'), row.get('name'))
        if key not in overview or datetime.fromisoformat(row['fetched_at']) >= datetime.fromisoformat(overview[key]['fetched_at']):
            overview[key] = row
    index = list(overview.values())
    matched=[]
    for row in index:
        for target in source.get((row.get('city_code'),normalized(row.get('store',''))),[]):
            matched.append({**row,'province':target.get('province',row.get('province')),
                'city':target.get('city',row.get('city')),'store':target['store'],
                'target_id':target['target_id'],'observed_store':row.get('store'),
                'region':target.get('region'),'source_id_namespace':target.get('source_id_namespace'),
                'source_store_id':target.get('source_store_id'),'source_sha256':target.get('source_sha256'),
                'source_sheet':target.get('source_sheet'),'source_row':target.get('source_row'),
                'identity_status':'exact_city_name_candidate_not_platform_identity_verified'})
    strict = [r for r in index if decimal_amount(r.get('price')) is not None
              and decimal_amount(r.get('original_price')) is not None]
    write_csv(destination/'本批次发现啤酒_含未匹配底册.csv', PRODUCT_FIELDS, index)
    write_csv(destination/'本批次合格发现价格.csv', PRODUCT_FIELDS, strict)
    write_csv(destination/'本批次底册同名候选商品.csv',PRODUCT_FIELDS,matched)
    candidate_fields=list(dict.fromkeys(PRODUCT_FIELDS+[k for r in matched for k in r]))
    write_csv(destination/'本批次底册同名候选审计.csv',candidate_fields,matched)
    write_csv(destination/'本批次未匹配底册商品.csv',PRODUCT_FIELDS,[r for r in index if not r['source_target_ids']])
    fields = list(dict.fromkeys(PRODUCT_FIELDS + [k for r in audit for k in r]))
    write_csv(destination/'本批次发现审计.csv', fields, audit)
    raw_fields=list(dict.fromkeys(PRODUCT_FIELDS+[k for r in raw_audit for k in r]))
    write_csv(destination/'本批次原始价格审计.csv', raw_fields, raw_audit)
    write_csv(destination/'本批次优惠规则明细.csv',DETAIL_FIELDS,promotion_details)
    write_csv(destination/'本批次优惠字段缺口.csv',BACKLOG_FIELDS,promotion_pending)
    write_csv(destination/'本批次合格价格观测.csv',fields,[r for r in audit if decimal_amount(r.get('price')) is not None
              and decimal_amount(r.get('original_price')) is not None])
    write_csv(destination/'原价与普通优惠价统计.csv', STAT_FIELDS, price_statistics(audit))
    summary = dict(generated_at=now(), started_at=run['started_at'], fresh_observations=len(audit),
        data_contract_version=3,export_features=['fresh_only','nulls','store_header_coupon_clusters',
            'ice_accessory_exclusion','evidence_bound_visual_reviews','raw_price_ledger'],
        displayed_name_groups=len(index), accepted_price_groups=len(strict),
        accepted_price_observations=sum(decimal_amount(r.get('price')) is not None
                                        and decimal_amount(r.get('original_price')) is not None for r in audit),
        observed_store_names=len({(r.get('city_code'),r.get('store')) for r in index}),
        workbook_name_candidate_groups=sum(bool(r['source_target_ids']) for r in index),
        workbook_candidate_targets=len({r['target_id'] for r in matched}),
        all_stores_verified=False, all_variants_verified=False, coverage_complete=False,
        worker_manifest=str((directory/'run.json').resolve()),
        note='Current-run discoveries only. Exact city/name candidates are not verified platform identities. Raw snapshot contains labeled history; fresh CSV never imports history.')
    (destination/'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    pointer = directory/'latest-discovery-snapshot.json'
    temporary = pointer.with_suffix('.tmp')
    temporary.write_text(json.dumps(dict(directory=str(destination.resolve()), **summary), ensure_ascii=False, indent=2), encoding='utf-8')
    temporary.replace(pointer)
    if publish_root:publish_snapshot(destination,directory,summary)
    return dict(directory=str(destination.resolve()), **summary)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--directory', required=True)
    parser.add_argument('--workbook', required=True)
    parser.add_argument('--publish-root',action='store_true',help='Publish stable data filenames inside this result batch')
    args = parser.parse_args()
    print(json.dumps(checkpoint(args.directory, args.workbook,publish_root=args.publish_root), ensure_ascii=False, indent=2))
