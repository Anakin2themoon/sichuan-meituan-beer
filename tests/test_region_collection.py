from pathlib import Path
import pytest
from beer_system.region_collection import load_targets, select_targets, collect_region, product_rows


def test_actual_workbook_selection_and_provenance():
    targets = load_targets(Path(__file__).resolve().parents[1] / '各大区门店分表.xlsx')
    selected = select_targets(targets, region='成都大区', province='四川省', city='510100')
    assert selected and all(t['city_code'] == '510100' and t['region'] == '成都大区' for t in selected)
    assert all(t['source_row'] and len(t['source_sha256']) == 64 for t in selected)
    assert select_targets(targets, region='不存在的大区') == []


def test_product_export_excludes_old_other_city_and_unentered_rows():
    target = dict(target_id='t', region='r', province='四川省', city='成都', city_code='510100', store='啤酒店（东店）')
    start = '2026-11-07T10:00:00+08:00'
    base = dict(origin='live_ui', city_code='510100', channel='flash', store=target['store'],
                fetched_at=start, price_mapping_basis='native_price_regions_visual_labels_unreviewed',
                name='啤酒', sales='月售100+', price='8', original_price='10',
                price_status='observed_price_passed_rules', price_semantics='ordinary',
                source_review_status='no_block_detected_in_region_captures')
    records = [base, dict(base, city_code='510300'), dict(base, store='啤酒店（西店）'),
               dict(base, fetched_at='2026-11-06T10:00:00+08:00'), dict(base, price_mapping_basis='directory'),
               dict(base, price_semantics='unverified')]
    goods = product_rows(target, records, start)
    assert len(goods) == 2 and goods[0]['优惠价格'] == '8' and goods[0]['销量'] == '月售100+'
    assert goods[1]['优惠价格'] == ''


def test_execute_requires_explicit_scope(tmp_path):
    source = Path(__file__).resolve().parents[1] / '各大区门店分表.xlsx'
    with pytest.raises(ValueError, match='execute_requires'):
        collect_region(source, tmp_path / 'run', execute=True)
    assert not (tmp_path / 'run').exists()


def test_dry_plan_never_calls_device(tmp_path, monkeypatch):
    import beer_system.city_collection as city
    monkeypatch.setattr(city, 'collect_city', lambda *a, **kw: pytest.fail('dry plan navigated'))
    source = Path(__file__).resolve().parents[1] / '各大区门店分表.xlsx'
    report = collect_region(source, None, region='成都大区', city='成都', store_limit=2)
    assert len(report['targets']) == 2 and not report['coverage_complete']

def test_offset_pages_through_selected_stores():
    source = Path(__file__).resolve().parents[1] / '各大区门店分表.xlsx'
    first = collect_region(source, None, region='成都大区', city='成都', store_limit=2)
    second = collect_region(source, None, region='成都大区', city='成都', store_limit=2, store_offset=2)
    assert {t['target_id'] for t in first['targets']}.isdisjoint(t['target_id'] for t in second['targets'])
    assert first['total_selected'] == second['total_selected']


def fake_batch(tmp_path, monkeypatch, collector):
    import csv
    import beer_system.region_collection as region
    import beer_system.city_collection as city
    import beer_system.platform_beer as platform
    import beer_system.device_gate as gate
    from beer_system.store import now
    targets = [dict(target_id=name, region='测试大区', province='四川省', city='成都', city_code='510100',
                    store=name, source_sha256='a'*64, status='pending') for name in ('东店', '西店')]
    monkeypatch.setattr(region, 'ROOT', tmp_path)
    monkeypatch.setenv('ANDROID_UDID', 'synthetic-test-device')
    monkeypatch.setattr(region, 'load_targets', lambda path: targets)
    monkeypatch.setattr(gate, 'assert_device_allowed', lambda udid: None)
    current = {}
    def collect(*args, **kwargs):
        current['store'] = kwargs['target_store_name']
        current['result'] = collector(current['store'])
        return current['result']
    def export(destination):
        destination.mkdir()
        rows = [] if current['result'].get('empty') else [dict(origin='live_ui', channel='flash',
            city_code='510100', province='四川省', store=current['store'], fetched_at=now(),
            sampling_location='天府广场', name='啤酒500ml×6罐', price='30', original_price='36', sales='月售100+',
            price_mapping_basis='native_price_regions_visual_labels_unreviewed',
            price_status='observed_price_passed_rules', price_semantics='ordinary',
            source_review_status='no_block_detected_in_region_captures')]
        fields = list(rows[0]) if rows else ['origin']
        with (destination/'all_platform_beer_observations.csv').open('w', encoding='utf-8-sig', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=fields); writer.writeheader(); writer.writerows(rows)
    monkeypatch.setattr(city, 'collect_city', collect)
    monkeypatch.setattr(platform, 'export_platform_beer', export)
    return region


def test_round_robin_retry_and_exact_business_csv(tmp_path, monkeypatch):
    import csv
    calls = []
    def collector(store):
        calls.append(store)
        return dict(status='partial', empty=store == '东店' and calls.count(store) == 1)
    module = fake_batch(tmp_path, monkeypatch, collector)
    report = module.collect_region('source', region='测试大区', execute=True, retry_delay=0)
    assert calls == ['东店', '西店', '东店']
    assert report['product_rows'] == 2 and report['unresolved_stores'] == 0
    assert report['coverage_complete'] is False
    destination = Path(report['destination'])
    assert destination.parent == tmp_path/'result'
    with (destination/'大区啤酒商品.csv').open(encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        assert reader.fieldnames == ['province','city','sampling_location','store','name','price','original_price','sales',
                                    'product_discount','full_reduction_activity','coupon','red_packet_amount']
        rows = list(reader)
    assert {r['store'] for r in rows} == {'东店', '西店'}
    assert all(r['sampling_location'] == '天府广场' and r['sales'] == '月售100+' for r in rows)
    assert all(r['product_discount'] == '6.00' and r['red_packet_amount'] == 'NULL' for r in rows)


def test_block_stops_batch_and_resume_rechecks_gate(tmp_path, monkeypatch):
    import beer_system.device_gate as gate
    calls = []
    def collector(store):
        calls.append(store)
        return dict(status='blocked', reason='captcha')
    module = fake_batch(tmp_path, monkeypatch, collector)
    report = module.collect_region('source', region='测试大区', execute=True, retry_delay=0)
    assert calls == ['东店'] and report['status'] == 'blocked'
    def blocked(udid):
        raise RuntimeError('device_blocked_manual_review_required:captcha')
    monkeypatch.setattr(gate, 'assert_device_allowed', blocked)
    resumed = module.collect_region('source', report['destination'], region='测试大区', execute=True,
                                    retry_delay=0, resume=True)
    assert calls == ['东店'] and resumed['status'] == 'blocked'
    with pytest.raises(ValueError, match='configuration_changed'):
        module.collect_region('source', report['destination'], region='测试大区', execute=True,
                              retry_delay=0, page_limit=2, resume=True)


def test_retry_exhaustion_and_unknown_error_stops(tmp_path, monkeypatch):
    calls = []
    def collector(store):
        calls.append(store)
        return dict(status='partial', empty=True)
    module = fake_batch(tmp_path, monkeypatch, collector)
    report = module.collect_region('source', region='测试大区', execute=True, retry_delay=0, retry_rounds=2)
    assert calls == ['东店', '西店', '东店', '西店']
    assert all(s['status'] == 'retry_exhausted' and s['attempts'] == 2 for s in report['states'])
    assert report['product_rows'] == 0 and report['unresolved_stores'] == 2
    with pytest.raises(ValueError, match='subdirectory_of_project_result'):
        module.collect_region('source', tmp_path/'outside', region='测试大区', execute=True)


def test_latest_rejection_never_backfills_old_price():
    from beer_system.region_collection import latest_rows
    old = dict(target_id='t', sampling_location='广场', name='啤酒500ml', price='8', fetched_at='2026-11-07T10:00:00+08:00')
    new = dict(old, price='', fetched_at='2026-11-07T11:00:00+08:00')
    assert latest_rows([new, old]) == [new]


def test_resume_after_manual_clear_keeps_attempt_history_and_finishes_pending(tmp_path, monkeypatch):
    calls = []
    def collector(store):
        calls.append(store)
        return dict(status='blocked', reason='captcha') if len(calls) == 1 else dict(status='partial')
    module = fake_batch(tmp_path, monkeypatch, collector)
    first = module.collect_region('source', region='测试大区', execute=True, retry_delay=0)
    resumed = module.collect_region('source', first['destination'], region='测试大区', execute=True,
                                    retry_delay=0, resume=True)
    assert calls == ['东店', '东店', '西店']
    assert resumed['product_rows'] == 2 and len(resumed['steps']) == 3
    assert [s['attempts'] for s in resumed['states']] == [2, 1]


def test_unknown_failure_stops_instead_of_polling(tmp_path, monkeypatch):
    calls = []
    def collector(store):
        calls.append(store)
        raise ValueError('unobserved_app_version')
    module = fake_batch(tmp_path, monkeypatch, collector)
    report = module.collect_region('source', region='测试大区', execute=True, retry_delay=0)
    assert calls == ['东店'] and report['status'] == 'needs_review'
    assert report['unresolved_stores'] == 2 and report['product_rows'] == 0


def test_nested_district_failures_cannot_be_hidden_by_partial_city_status():
    from beer_system.region_collection import failure_kind
    assert failure_kind(dict(status='partial', steps=[dict(status='blocked', reason='restricted')])) == 'blocked'
    assert failure_kind(dict(status='partial', steps=[dict(status='needs_review', reason='timeout')])) == 'retry_pending'
    assert failure_kind(dict(status='needs_review',reason='device_context_requires_review',
        steps=[dict(status='needs_review',reason='store_page_navigation_window_mismatch')]))=='retry_pending'
    assert failure_kind(dict(status='needs_review',reason='store_context_timestamp_in_future'))=='needs_review'
    assert failure_kind(dict(status='needs_review', reason='three_consecutive_region_failures', steps=[
        dict(status='needs_review', reason='timeout'), dict(status='needs_review', reason='unknown_view')])) == 'needs_review'


def test_all_regions_includes_unassigned_and_requires_explicit_scope(tmp_path, monkeypatch):
    module = fake_batch(tmp_path, monkeypatch, lambda store: dict(status='partial'))
    report = module.collect_region('source', all_regions=True, store_limit=None, execute=True, retry_delay=0)
    assert report['scheduled_stores'] == 2 and report['schema_version'] == 3
    with pytest.raises(ValueError, match='mutually_exclusive'):
        module.collect_region('source', region='测试大区', all_regions=True)


def test_low_and_conditional_price_rechecked_even_if_upstream_accepts():
    target = dict(target_id='t', region='r', province='四川省', city='成都', city_code='510100', store='东店')
    base = dict(origin='live_ui', city_code='510100', channel='flash', store='东店',
        fetched_at='2026-11-07T10:00:00+08:00', sampling_location='广场', name='啤酒500ml',
        price='0.1', original_price='10', price_status='observed_price_passed_rules', price_semantics='ordinary',
        source_review_status='no_block_detected_in_region_captures',
        price_mapping_basis='native_price_regions_visual_labels_unreviewed')
    records = [base, dict(base, price='8', price_raw='首瓶8元'), dict(base, province='云南省'),
               dict(base, price='8', original_price='8')]
    goods = product_rows(target, records, base['fetched_at'])
    assert len(goods) == 3 and [r['price'] for r in goods] == ['', '', '8']
    assert goods[-1]['original_price'] == '8'
