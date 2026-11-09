"""Durable province breadth pass with fresh-only CSV and explicit coverage gaps.

This is a bounded real UI executor, not proof of an exhaustive platform census.
"""
import argparse
import csv
import json
import os
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from .city_collection import collect_city
from .device_gate import assert_device_allowed
from .liquor_catalogue import FIELDS
from .platform_beer import export_platform_beer
from .reference_matching import store_name_candidates, spec_candidates
from .visual_price_review import apply_reviews
from .store import now, rows


def read_csv(path):
    with path.open(encoding='utf-8-sig', newline='') as handle:
        return list(csv.DictReader(handle))


def write_csv(path, records, fields):
    temporary = path.with_name(path.name + '.' + uuid4().hex + '.tmp')
    with temporary.open('w', encoding='utf-8-sig', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction='ignore')
        writer.writeheader()
        writer.writerows(records)
    temporary.replace(path)


def fresh_rows(records, started_at):
    start = datetime.fromisoformat(started_at)
    return [r for r in records if r.get('fetched_at') and datetime.fromisoformat(r['fetched_at']) >= start]


def discovery_checked_codes(city_results):
    """A failed native selection is still pending, even if it was attempted."""
    return {step['district_code'] for result in city_results for step in result.get('steps', [])
            if step.get('shop_search', {}).get('evidence_ids')}


def strict_current_prices(observed, audit):
    """Unverified presentation labels never qualify as an ordinary offer."""
    observed = [dict(r) for r in observed]
    audit = [dict(r) for r in audit]
    audited = {r.get('observation_id') for r in audit}
    for row in observed:
        semantics = row.get('price_semantics') or ''
        if 'unverified' in semantics or semantics in {'', 'unresolved', 'source_unspecified'}:
            reasons = list(filter(None, row.get('rejection_reasons', '').split('|')))
            reasons.append('unverified_price_semantics_requires_review')
            row['rejection_reasons'] = '|'.join(dict.fromkeys(reasons))
            row['price_status'] = 'excluded_see_price_audit'
            if row.get('observation_id') not in audited:
                audit.append(dict(row))
                audited.add(row.get('observation_id'))
            row.update(price='', price_raw='', unit_price_500ml='')
    return observed, audit


def snapshot_results(directory, run):
    """History lives in a separately labeled folder, never in current-run prices."""
    export_dir = directory / ('history-snapshot-' + uuid4().hex)
    snapshot = export_platform_beer(export_dir)
    fields = list(read_csv(export_dir / 'all_platform_beer_observations.csv')[0]) if snapshot['observations'] else list(FIELDS)
    observed = [r for r in fresh_rows(read_csv(export_dir / 'all_platform_beer_observations.csv'), run['started_at']) if r.get('origin')=='live_ui']
    audit = [r for r in fresh_rows(read_csv(export_dir / 'platform_beer_price_audit.csv'), run['started_at']) if r.get('origin')=='live_ui']
    observed, audit = strict_current_prices(observed, audit)
    review_path = directory / 'price_visual_reviews.json'
    if review_path.exists():
        observed, audit = apply_reviews(observed, audit, json.loads(review_path.read_text(encoding='utf-8'))['reviews'])
    for row in observed + audit:
        row['sampling_district_code'] = row.get('district_code', '')
        row['sampling_district'] = row.get('district', '')
        row['district_code'], row['district'] = '', ''
        entered = row.get('price_mapping_basis') in {'native_price_regions_visual_labels_unreviewed', 'food_visible_card_unqualified'}
        row['store_name_basis'] = 'entered_store_display' if entered else 'directory_display_requires_full_branch_review'
        row['store_full_name'] = row.get('store', '') if entered else ''
        row['city_basis'] = 'sampling_city_context_not_store_address_verification'
    fields += ['sampling_district_code','sampling_district','store_name_basis','city_basis',
               'store_full_name','original_price_basis','visual_review_evidence','visually_read_name','visual_review_note']
    accepted = [r for r in observed if r.get('price_status') == 'observed_price_passed_rules'
                and r.get('source_review_status') in {'no_block_detected_in_region_captures', 'no_block_detected_in_food_source_captures'}
                and r.get('origin') == 'live_ui' and r.get('price') and r.get('store_full_name')]
    write_csv(directory / '本批次啤酒商品.csv', [dict(r, run_id=run['run_id']) for r in observed], ['run_id'] + fields)
    write_csv(directory / '本批次合格啤酒价格.csv', [dict(r, run_id=run['run_id']) for r in accepted], ['run_id'] + fields)
    write_csv(directory / '本批次价格审计.csv', [dict(r, run_id=run['run_id']) for r in audit], ['run_id'] + fields)
    for source, output in [('beer_identity_review.csv', '本批次啤酒身份待核查.csv'),
                           ('beer_mixed_bundle_review.csv', '本批次混合套餐待核查.csv')]:
        candidates = [r for r in fresh_rows(read_csv(export_dir / source), run['started_at']) if r.get('origin')=='live_ui']
        write_csv(directory / output, [dict(r, run_id=run['run_id']) for r in candidates], ['run_id'] + fields)
    counties = read_csv(directory / 'plan/county_tasks.csv')
    steps = {step['district_code']: step for city in run.get('city_results', []) for step in city.get('steps', [])}
    for county in counties:
        step = steps.get(county['district_code'])
        county['run_status'] = step['status'] if step else 'not_run'
        county['reason'] = step.get('reason', '') if step else run.get('reason', 'not_reached_in_breadth_pass')
        county['attempted'] = bool(step)
        county['menu_status'] = 'partial' if step and step.get('shop_menus') else 'not_run'
        county['discovery_status'] = 'bounded_search_observed' if step and step.get('shop_search',{}).get('evidence_ids') else 'not_run_this_run'
        county['point_status'] = 'food_confirmed_flash_delivery_unverified' if step and step.get('binding') else 'not_verified_this_run'
    write_csv(directory / '本批次区县覆盖.csv', counties, list(counties[0]))
    channel_coverage = []
    for county in counties:
        for channel in ('flash','food'):
            channel_coverage.append({'city_code':county['city_code'] if 'city_code' in county else '',
                'district_code':county['district_code'],'channel':channel,
                'discovery_status':county['discovery_status'] if channel=='flash' else 'not_run',
                'menu_status':county['menu_status'] if channel=='flash' else 'not_run',
                'reason':county['reason'] if channel=='flash' else 'food_collection_adapter_not_executed_in_this_phase'})
    write_csv(directory / '本批次区县频道覆盖.csv',channel_coverage,
              ['city_code','district_code','channel','discovery_status','menu_status','reason'])
    discoveries = fresh_rows(rows('''SELECT d.id discovery_id,c.city_code,a.name city,c.location_label sampling_location,
        d.shop_name_raw store,d.query_raw query,d.shop_sales_raw,d.delivery_raw,d.minimum_order_raw,d.evidence_id,
        d.observed_at fetched_at,'flash' channel,'displayed_search_name_requires_identity_review' identity_status
        FROM flash_shop_discoveries d JOIN flash_city_contexts c ON c.id=d.city_context_id
        JOIN areas a ON a.code=c.city_code ORDER BY d.observed_at,d.id'''),run['started_at'])
    discovery_fields=['discovery_id','city_code','city','sampling_location','store','query','shop_sales_raw',
                      'delivery_raw','minimum_order_raw','evidence_id','fetched_at','channel','identity_status']
    write_csv(directory/'本批次发现门店.csv',discoveries,discovery_fields)
    targets = read_csv(directory / 'plan/store_targets.csv')
    targets = store_name_candidates(targets, observed + discoveries)
    for target in targets:
        target['run_id'] = run['run_id']
    write_csv(directory / '本批次门店全名及待办.csv', targets, list(targets[0]))
    spec_matches = spec_candidates(observed, read_csv(directory / 'plan/spec_reference.csv'))
    write_csv(directory / '本批次规格参考匹配.csv', spec_matches,
              ['observation_id','store','product_name','match_status','reference_upcs','reference_volume_ml',
               'reference_pack_count','reference_rows','observed_spec_overwritten'])
    run['csv_summary'] = dict(new_beer_observations=len(observed), accepted_price_rows=len(accepted),
                              price_excluded_rows=len(observed)-len(accepted),
                              displayed_goods_groups=len({(r.get('city_code'),r.get('sampling_location'),r.get('channel'),r.get('store'),r.get('name')) for r in observed}),
                              price_audit_rows=len(audit), counties_attempted=len(steps),
                              counties_total=len(counties), provided_store_rows=len(targets),
                              registry_identities_verified=0, history_snapshot=str(export_dir.resolve()))
    run['csv_summary']['discovered_store_name_groups'] = len({(d['city_code'],d['sampling_location'],d['store']) for d in discoveries})
    run['csv_summary']['observed_goods_channels'] = sorted({r.get('channel') for r in observed})
    run['csv_summary']['search_keywords_with_recorded_storefronts'] = sorted({r['query'] for r in discoveries})
    run['csv_summary']['all_platform_skus_verified'] = False
    return run['csv_summary']


def execute(directory, *, discovery_pass=False):
    directory = Path(directory)
    run_path = directory / 'run.json'
    run = json.loads(run_path.read_text(encoding='utf-8'))
    if run['status'] != 'preflight_passed':
        raise ValueError('fresh_normal_preflight_required')
    run.setdefault('city_results', [])
    run.update(status='running', auto_running=True, auto_retry=False, coverage_complete=False,
               execution_scope='bounded_county_breadth_pass',
               unresolved_capabilities=['registry_identity_resolver', 'adaptive_extra_points', 'exhaustive_variants', 'food_search_adapter'])

    def save():
        temporary = run_path.with_suffix('.tmp')
        temporary.write_text(json.dumps(run, ensure_ascii=False, indent=2), encoding='utf-8')
        temporary.replace(run_path)
        (directory.parents[1] / 'current_registry_run.json').write_text(json.dumps(run, ensure_ascii=False, indent=2), encoding='utf-8')

    save()
    try:
        cities = read_csv(directory / 'plan/city_tasks.csv')
        if discovery_pass:
            cities.sort(key=lambda city: city['city_code']=='510100')
        run['phase']='county_discovery' if discovery_pass else 'bounded_menu_pilot'
        save()
        for city in cities:
            assert_device_allowed(os.environ['ANDROID_UDID'])
            previous=(discovery_checked_codes(run['city_results']) if discovery_pass else
                      {step['district_code'] for result in run['city_results'] for step in result.get('steps', [])})
            codes=[r['district_code'] for r in read_csv(directory/'plan/county_tasks.csv')
                   if r['city_code']==city['city_code'] and r['district_code'] not in previous]
            if not codes:continue
            result = collect_city(city['city_code'], execute=True, include_covered=True,
                                  limit=20, page_limit=3 if discovery_pass else 10, product_scope='all',
                                  menu_shop_limit=0 if discovery_pass else 3, menu_page_limit=60, native_service_chain=True,
                                  merchant_scope='beer_all_merchants', shop_query='啤酒',
                                  only_district_codes=codes,
                                  output=directory / (('discovery-' if discovery_pass else '') + city['city_code'] + '.json'))
            run['city_results'].append(result)
            snapshot_results(directory, run)
            save()
            if result['status'] == 'blocked':
                run.update(status='blocked', reason='manual_platform_recovery_required')
                break
            if result.get('reason') in {'device_context_requires_review', 'city_selection_unresolved'}:
                run.update(status='needs_review', reason=result['reason'])
                break
        if run['status'] == 'running':
            run.update(status='partial', reason='breadth_pass_finished_with_unresolved_registry_and_variant_tasks')
    except Exception as error:
        try:
            assert_device_allowed(os.environ['ANDROID_UDID'])
            status = 'needs_review'
        except RuntimeError:
            status = 'blocked'
        run.update(status=status, reason=getattr(error, 'reason', str(error)))
    finally:
        run.update(auto_running=False, finished_at=now())
        save()
        snapshot_results(directory, run)
        save()
        (directory / 'summary.md').write_text(
            '# 本轮全川请求的实际运行结果\n\n'
            + f"批次：{run['run_id']}；状态：{run['status']}。\n\n"
            + '本轮为真实页面有界广度采集；未证明全省、全部门店或全部规格完整。\n\n'
            + json.dumps(run['csv_summary'], ensure_ascii=False, indent=2)
            + '\n\n历史快照单独保存，不是本轮新采集价格。门店身份解析及其他缺口见 run.json。\n', encoding='utf-8')
    return run


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--run-directory', type=Path, required=True)
    parser.add_argument('--discovery-pass', action='store_true', help='All remaining counties first; menus stay pending')
    args = parser.parse_args()
    result=execute(args.run_directory, discovery_pass=args.discovery_pass)
    print(json.dumps({k:result[k] for k in ('run_id','status','reason','csv_summary') if k in result}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
