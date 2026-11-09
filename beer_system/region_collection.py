"""Workbook-driven batches using the existing native city/menu and price rules."""
import csv
import hashlib
import json
import os
import re
import time
import uuid
from collections import Counter
from datetime import datetime
from pathlib import Path

from .coverage_plan import workbook_rows, normalized, ROOT
from .promotion_export import (PROMOTION_FIELDS, DETAIL_FIELDS, BACKLOG_FIELDS, csv_value,
                               missing, decimal_amount, promotion_summary)


def load_targets(path):
    path = Path(path)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    cities = json.loads((ROOT / 'config/sichuan_cities.json').read_text(encoding='utf-8'))
    aliases = {normalized(c['name']): c['code'] for c in cities}
    aliases.update({normalized(c['name'][:-1]): c['code'] for c in cities if c['name'].endswith('市')})
    headers, targets = {}, []
    for sheet, line, values, formulas in workbook_rows(path):
        labels = {v.strip(): k for k, v in values.items()}
        if {'省份', '城市', '店名', '区域'} <= labels.keys():
            headers[sheet] = labels
            continue
        if sheet not in headers:
            continue
        h = headers[sheet]
        def cell(label):
            return values.get(h.get(label, ''), '').strip()
        if not cell('店名'):
            continue
        province, city = cell('省份'), cell('城市')
        code = aliases.get(normalized(city), '') if province in {'四川', '四川省'} else ''
        targets.append(dict(target_id=f'{digest[:12]}:{sheet}:{line}', region=cell('区域'),
            province=province, city=city, city_code=code, store=cell('店名'),
            source_store_id=cell('门店ID'), source_id_namespace='provided_list_not_platform_id',
            source_sheet=sheet, source_row=line, source_sha256=digest,
            status='pending' if code and not formulas else 'input_review'))
    if not targets:
        raise ValueError('no_store_rows_with_required_headers')
    return targets


def select_targets(targets, *, region=None, province=None, city=None):
    province_key = lambda value: normalized(value).removesuffix('省')
    city_key = lambda value: normalized(value).removesuffix('市')
    return [t for t in targets if (region is None or normalized(t['region']) == normalized(region))
            and (province is None or province_key(t['province']) == province_key(province))
            and (city is None or city_key(t['city']) == city_key(city) or t['city_code'] == city)]


def catalog(targets):
    groups = Counter((t['region'], t['province'], t['city'], t['city_code']) for t in targets)
    return [dict(region=r, province=p, city=c, city_code=code, stores=n)
            for (r, p, c, code), n in sorted(groups.items())]


def product_rows(target, observations, started_at):
    """Scope to fresh, entered menus; keep price rejection semantics and raw sales."""
    result = []
    for row in observations:
        if (row.get('origin') != 'live_ui' or row.get('city_code') != target['city_code']
                or (row.get('province') and row['province'] not in {'四川', '四川省'})
                or row.get('channel') != 'flash' or normalized(row.get('store', '')) != normalized(target['store'])
                or not row.get('fetched_at') or datetime.fromisoformat(row['fetched_at']) < datetime.fromisoformat(started_at)
                or row.get('price_mapping_basis') != 'native_price_regions_visual_labels_unreviewed'):
            continue
        from .price_quality import screen_price
        quality = screen_price(row.get('price'), row.get('original_price'),
                               row.get('price_semantics', ''), row.get('price_raw', ''), row.get('name', ''))
        passed = (quality['include'] and row.get('price_status') == 'observed_price_passed_rules'
                  and row.get('source_review_status') == 'no_block_detected_in_region_captures'
                  and 'unverified' not in row.get('price_semantics', '')
                  and row.get('price_semantics') not in {'', 'unresolved', 'source_unspecified'})
        result.append(dict(province=target['province'], city=target['city'],
            sampling_location=row.get('sampling_location', ''), store=target['store'],
            name=row.get('name', ''), price=row.get('price', '') if passed else '',
            original_price=row.get('original_price', ''), sales=row.get('sales', ''),
            observed_store=row.get('store', ''), raw_price=row.get('price', ''),
            source_store_id=target.get('source_store_id', ''), source_sha256=target.get('source_sha256', ''),
            source_sheet=target.get('source_sheet', ''), source_row=target.get('source_row', ''),
            target_id=target['target_id'], 大区=target['region'], 省份=target['province'],
            城市=target['city'], 门店=target['store'], 商品名字=row.get('name', ''),
            原始价格=row.get('original_price', ''), 优惠价格=row.get('price', '') if passed else '',
            销量=row.get('sales', ''), 价格状态=row.get('price_status', ''),
            价格语义=row.get('price_semantics', ''), 价格审计原因='|'.join(filter(None, [row.get('rejection_reasons', ''), *quality['reasons']])),
            evidence_id=row.get('evidence_id', ''), observation_id=row.get('observation_id', ''),
            fetched_at=row.get('fetched_at', ''), identity_status='exact_city_branch_name_candidate'))
    return result


# Stable public contract. Never add provenance columns to this business table.
PRODUCT_FIELDS = ['province', 'city', 'sampling_location', 'store', 'name', 'price', 'original_price', 'sales'] + PROMOTION_FIELDS
AUDIT_FIELDS = PRODUCT_FIELDS + ['target_id', '大区', 'source_store_id', 'source_sha256',
    'source_sheet', 'source_row', 'observed_store', 'raw_price', '价格状态', '价格语义', '价格审计原因',
    'evidence_id', 'observation_id', 'fetched_at', 'identity_status']
PENDING_FIELDS = ['target_id', 'region', 'province', 'city', 'store', 'status', 'attempts', 'reason']
RETRYABLE_REASONS = ('timeout', 'timed out', 'connection refused', 'connection reset',
                     'not_found', 'not_visible', 'no_beer', 'city_window_mismatch',
                     'store_page_navigation_window_mismatch')


def write_csv(path, fields, records, *, defer_locked=False):
    """Atomic UTF-8 BOM replacement; checkpoints never append duplicate rows."""
    from uuid import uuid4
    import time
    temporary = path.with_name(path.name+'.'+uuid4().hex+'.tmp')
    with temporary.open('w', encoding='utf-8-sig', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction='ignore', restval='NULL')
        writer.writeheader()
        writer.writerows({key: csv_value(value) for key, value in row.items()} for row in records)
    for attempt in range(3):
        try:
            temporary.replace(path);return path
        except PermissionError:
            if attempt<2:time.sleep(.05*(attempt+1));continue
            if not defer_locked:raise
    # Derived exports may be open in Excel/preview. The content-addressed
    # snapshot is immutable and remains directly reviewable until promotion.
    payload=temporary.read_bytes()
    snapshot=path.with_name(path.stem+'.snapshot-'+hashlib.sha256(payload).hexdigest()[:12]+path.suffix)
    if snapshot.exists():
        try:
            if snapshot.read_bytes()==payload:temporary.unlink();return snapshot
        except PermissionError:pass
        snapshot=path.with_name(path.stem+'.snapshot-'+uuid4().hex[:12]+path.suffix)
    temporary.replace(snapshot)
    return snapshot


def latest_rows(observations):
    """Display-name index, NOT a SKU key. A newer rejected price hides an older price."""
    latest = {}
    for row in observations:
        key = (row['target_id'], normalized(row.get('sampling_location', '')), normalized(row['name']))
        if key not in latest or datetime.fromisoformat(row['fetched_at']) >= datetime.fromisoformat(latest[key]['fetched_at']):
            latest[key] = row
    return list(latest.values())


def output_directory(destination, region, resume=False):
    root = (ROOT / 'result').resolve()
    if destination is None:
        label = re.sub(r'[^\w\-\u4e00-\u9fff]', '_', region)[:60]
        destination = root / f'{label}-{datetime.now():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:6]}'
    path = Path(destination).resolve()
    if path == root or root not in path.parents:
        raise ValueError('region_output_must_be_subdirectory_of_project_result')
    if resume and not (path / 'run.json').is_file():
        raise ValueError('resume_requires_existing_run_json')
    if not resume:
        path.mkdir(parents=True, exist_ok=False)
    return path


def failure_kind(result):
    """Fail closed on unknown failures. Only explicitly recoverable errors are polled."""
    def failures(value):
        if isinstance(value, dict):
            if value.get('status') in {'blocked', 'needs_review', 'error', 'failed'}:
                yield value
            for child in value.values():
                yield from failures(child)
        elif isinstance(value, list):
            for child in value:
                yield from failures(child)
    problems = list(failures(result))
    encoded = json.dumps(result, ensure_ascii=False).casefold()
    if any(p['status'] == 'blocked' for p in problems) or any(x in encoded for x in (
            'device_blocked', 'h403', 'captcha', '身份核实', '验证码', 'access_denied', '登录限制')):
        return 'blocked'
    if problems:
        if any(x in encoded for x in ('unexpected_package', 'app_version', 'gate_state', 'identity_mismatch')):
            return 'needs_review'
        # Generic city wrappers do not hide unknown errors in individual districts.
        wrappers = {'device_context_requires_review', 'three_consecutive_region_failures'}
        reasons = [str(p.get('reason', '')).casefold() for p in problems
                   if p.get('reason') not in wrappers]
        return ('retry_pending' if reasons and all(any(x in reason for x in RETRYABLE_REASONS)
                                                   for reason in reasons) else 'needs_review')
    return None


def collect_region(path, destination=None, *, region=None, province=None, city=None, execute=False,
                   store_limit=10, store_offset=0, district_limit=20, page_limit=10, menu_page_limit=60,
                   retry_rounds=3, retry_delay=15, resume=False, all_regions=False):
    """Workbook scope -> city-confirmed exact branch -> menu -> screened price.

    retry_rounds is TOTAL attempts per target, including the first round. Each
    round visits its whole queue before retrying failures. Bounded backoff uses
    the same normal native search, never a bypass. Unknown/device restrictions
    stop the ENTIRE batch; --resume does not clear the persistent device gate.
    """
    from .store import now
    targets = load_targets(path)
    if all_regions and region:
        raise ValueError('all_regions_and_region_are_mutually_exclusive')
    selected = select_targets(targets, region=region, province=province, city=city)
    if not selected:
        raise ValueError('no_stores_match_region_province_city')
    if (store_offset < 0 or (store_limit is not None and store_limit < 1)
            or not 1 <= district_limit <= 20 or not 1 <= page_limit <= 20
            or not 1 <= menu_page_limit <= 60 or not 1 <= retry_rounds <= 5
            or not 0 <= retry_delay <= 60):
        raise ValueError('invalid_region_batch_limits')
    total_selected = len(selected)
    selected = selected[store_offset:]
    if not selected:
        raise ValueError('store_offset_outside_selection')
    scheduled = selected[:store_limit]
    config = dict(source_sha256=targets[0]['source_sha256'], region=region, all_regions=all_regions, province=province,
        city=city, store_offset=store_offset, store_limit=store_limit, district_limit=district_limit,
        page_limit=page_limit, menu_page_limit=menu_page_limit, retry_rounds=retry_rounds, retry_delay=retry_delay)
    report = dict(schema_version=3, config=config, store_offset=store_offset, total_selected=total_selected,
        execute=execute, catalog=catalog(selected), total_stores=len(selected), scheduled_stores=len(scheduled),
        coverage_complete=False, all_store_products_verified=False, steps=[], started_at=now(),
        auto_retry=True, auto_retry_restrictions=False)
    if not execute:
        report.update(targets=scheduled, output_root=str(ROOT / 'result'))
        return report
    if not region and not all_regions:
        raise ValueError('execute_requires_region_or_all_regions')
    device = os.environ.get('ANDROID_UDID')
    if not device:
        raise ValueError('ANDROID_UDID_required_load_use_toolchain_first')
    if resume and destination is None:
        raise ValueError('resume_requires_output')
    destination = output_directory(destination, region or '全四川所有大区', resume)
    observations = []
    if resume:
        report = json.loads((destination / 'run.json').read_text(encoding='utf-8'))
        if report.get('schema_version') != 3 or report.get('config') != config:
            raise ValueError('resume_source_or_configuration_changed')
        if [s['target']['target_id'] for s in report['states']] != [t['target_id'] for t in scheduled]:
            raise ValueError('resume_target_list_changed')
        with (destination / 'observations_audit.csv').open(encoding='utf-8-sig', newline='') as handle:
            observations = list(csv.DictReader(handle))
        # A stopped in-flight attempt is retried, never silently counted as success.
        for state in report['states']:
            if state['status'] in {'blocked', 'needs_review', 'running'}:
                state['status'] = 'retry_pending'
        report['resumed_at'] = now()
    else:
        report['states'] = [dict(target=t, status='pending' if t['status'] == 'pending' else 'input_review',
                                 attempts=0, reason='') for t in scheduled]
    report.update(status='running', destination=str(destination))
    report.pop('reason', None)
    from .city_collection import collect_city
    from .platform_beer import export_platform_beer
    from .device_gate import assert_device_allowed
    capture_cache = {}

    def valid_price(row):
        return (decimal_amount(row.get('price')) is not None and decimal_amount(row.get('original_price')) is not None
                and not missing(row.get('sampling_location')))

    def save():
        details, backlog = [], []
        for row in observations:
            summary, items, pending = promotion_summary(row, capture_cache)
            row.update(summary)
            details.extend(items)
            backlog.extend(pending)
        latest = latest_rows(observations)
        # Unknown sampling address is not a completed, attributable price observation.
        goods = [r for r in latest if valid_price(r)]
        overview = [r for r in latest if not missing(r.get('sampling_location'))]
        unresolved = [{**s['target'], **{k: s[k] for k in ('status', 'attempts', 'reason')}}
                      for s in report['states'] if s['status'] != 'observed_partial']
        report.update(product_rows=len(overview), accepted_price_rows=len(goods), audit_rows=len(observations),
            promotion_details=len(details), promotion_pending_fields=len(backlog), unresolved_stores=len(unresolved),
            remaining_stores=len(selected)-sum(s['status'] == 'observed_partial' for s in report['states']),
            checkpoint_at=now())
        write_csv(destination / '大区啤酒商品.csv', PRODUCT_FIELDS, overview)
        write_csv(destination / '合格啤酒价格.csv', PRODUCT_FIELDS, goods)
        write_csv(destination / '优惠明细.csv', DETAIL_FIELDS, details)
        write_csv(destination / '优惠待补采.csv', BACKLOG_FIELDS, backlog)
        write_csv(destination / 'observations_audit.csv', AUDIT_FIELDS, observations)
        write_csv(destination / '待补采门店.csv', PENDING_FIELDS, unresolved)
        temp = destination / 'run.tmp'
        temp.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        temp.replace(destination / 'run.json')

    save()
    try:
        while True:
            queue = [s for s in report['states'] if s['status'] in {'pending', 'retry_pending'}
                     and s['attempts'] < retry_rounds]
            if not queue:
                break
            if any(s['attempts'] for s in queue):
                # Waits <= 60 seconds; no repeated UI clicking during backoff.
                time.sleep(min(60, retry_delay * 2 ** (min(s['attempts'] for s in queue)-1)))
            for state in queue:
                target = state['target']
                # Mandatory even on resume, BEFORE any UI or retry.
                try:
                    assert_device_allowed(device)
                except RuntimeError as error:
                    state.update(status='blocked', reason=str(error))
                    report.update(status='blocked', reason=str(error))
                    return report
                state.update(status='running', attempts=state['attempts']+1)
                attempt_id = f'{report["states"].index(state):05d}-{state["attempts"]}'
                step = dict(target_id=target['target_id'], attempt=state['attempts'], started_at=now(), status='running')
                report['steps'].append(step)
                save()
                try:
                    result = collect_city(target['city_code'], limit=district_limit, page_limit=page_limit,
                        include_covered=True, execute=True, output=destination / f'store-{attempt_id}.json',
                        product_scope='all', menu_shop_limit=1, menu_page_limit=menu_page_limit,
                        native_service_chain=True, merchant_scope='beer_all_merchants',
                        shop_query=target['store'], target_store_name=target['store'])
                    step['collection'] = result
                    kind = failure_kind(result)
                    if kind in {'blocked', 'needs_review'}:
                        # Do not export unreviewed captures from a restricted attempt.
                        state.update(status=kind, reason=result.get('reason', kind))
                        step.update(status=kind, finished_at=now())
                        report.update(status=kind, reason=state['reason'])
                        return report
                    snapshot = destination / f'price-snapshot-{attempt_id}'
                    export_platform_beer(snapshot)
                    with (snapshot / 'all_platform_beer_observations.csv').open(encoding='utf-8-sig', newline='') as handle:
                        goods = product_rows(target, csv.DictReader(handle), step['started_at'])
                    observations.extend(goods)
                    valid = any(valid_price(r) for r in goods)
                    state.update(status='observed_partial' if valid and not kind else 'retry_pending',
                                 reason='' if valid and not kind else result.get('reason', 'unmatched_or_no_valid_beer_price'))
                    step.update(status=state['status'], product_rows=len(goods), finished_at=now())
                except Exception as error:
                    kind = failure_kind(dict(status='error', reason=str(error)))
                    state.update(status=kind, reason=f'{type(error).__name__}: {error}')
                    step.update(status=kind, reason=state['reason'], finished_at=now())
                    if kind != 'retry_pending':
                        report.update(status=kind, reason=state['reason'])
                        return report
                save()
        for state in report['states']:
            if state['status'] == 'retry_pending':
                state['status'] = 'retry_exhausted'
        report['status'] = 'partial'
    finally:
        report['finished_at'] = now()
        save()
    return report


