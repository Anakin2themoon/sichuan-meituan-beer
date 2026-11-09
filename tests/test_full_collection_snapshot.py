import csv
import json
from pathlib import Path

from beer_system.full_collection_snapshot import fresh_observations, checkpoint, price_statistics


def test_fresh_snapshot_excludes_history_and_non_live_imports():
    base = dict(origin='live_ui', fetched_at='2026-11-08T04:32:01+08:00')
    rows = [base, dict(base, origin='fixture'), dict(base, origin='user_import'),
            dict(base, fetched_at='2026-11-07T04:32:01+08:00')]
    assert fresh_observations(rows, '2026-11-08T04:32:00+08:00') == [base]


def test_snapshot_keeps_discoveries_separate_and_unknown_prices_null(tmp_path, monkeypatch):
    import beer_system.full_collection_snapshot as module
    root = tmp_path/'run'; root.mkdir()
    (root/'run.json').write_text(json.dumps(dict(started_at='2026-11-08T04:32:00+08:00',
        config=dict(source_sha256='sha'))),encoding='utf-8')
    monkeypatch.setattr(module,'load_targets',lambda path:[dict(source_sha256='sha', target_id='t', city_code='510100', store='东店')])
    base = dict(origin='live_ui', fetched_at='2026-11-08T04:32:01+08:00', city_code='510100',
        province='四川省', city='成都市', sampling_location='广场', channel='flash', store='西店', name='啤酒500ml',
        price='', original_price='10.00', price_semantics='ordinary', price_status='observed_price_passed_rules',observation_id='o',
        source_review_status='no_block_detected_in_region_captures', evidence_id='')
    def export(directory):
        directory.mkdir(parents=True)
        with (directory/'all_platform_beer_observations.csv').open('w',encoding='utf-8-sig',newline='') as f:
            writer=csv.DictWriter(f,fieldnames=list(base));writer.writeheader();writer.writerow(base)
            writer.writerow(dict(base,fetched_at='2026-11-07T04:32:01+08:00'))
        with (directory/'platform_beer_price_audit.csv').open('w',encoding='utf-8-sig',newline='') as f:
            writer=csv.DictWriter(f,fieldnames=list(base));writer.writeheader();writer.writerow(dict(base,price='0.10'))
    monkeypatch.setattr(module,'export_platform_beer',export)
    result=checkpoint(root,'source')
    assert result['fresh_observations']==1 and result['accepted_price_groups']==0
    assert result['workbook_name_candidate_groups']==0
    with (Path(result['directory'])/'本批次发现啤酒_含未匹配底册.csv').open(encoding='utf-8-sig',newline='') as f:
        row=next(csv.DictReader(f))
    assert row['store']=='西店' and row['price']=='NULL' and row['red_packet_amount']=='NULL'
    assert row['original_price']=='10.00'
    with (Path(result['directory'])/'本批次发现审计.csv').open(encoding='utf-8-sig',newline='') as f:
        assert next(csv.DictReader(f))['raw_observed_price']=='0.10'


def test_price_statistics_excludes_null_and_uses_paired_discounts_only():
    base=dict(province='四川省',city='成都',sampling_location='广场',channel='flash',store='东店',
              name='啤酒500ml×6罐',fetched_at='2026-11-08T04:32:01+08:00')
    rows=[dict(base,original_price='12',price='10'), dict(base,original_price='30',price='NULL'),
          dict(base,original_price='NULL',price='8'),dict(base,name='啤酒500ml×12罐',original_price='60',price='50')]
    stats=price_statistics(rows)
    assert len(stats)==2
    first=stats[0]
    assert first['observation_count']==3 and first['paired_price_count']==1
    assert first['original_price_mean']=='21.00' and first['price_mean']=='9.00'
    assert first['paired_discount_mean']=='2.00'  # Not 21-9.


def test_explicit_publish_stays_in_result_and_preserves_worker_manifest(tmp_path,monkeypatch):
    import pytest
    import beer_system.full_collection_snapshot as module
    monkeypatch.setattr(module,'ROOT',tmp_path)
    directory=tmp_path/'result/run';directory.mkdir(parents=True)
    snapshot=directory/'snapshot';snapshot.mkdir()
    worker=directory/'run.json';worker.write_text('{"status":"running"}',encoding='utf-8')
    names=['本批次发现啤酒_含未匹配底册.csv','本批次合格发现价格.csv','本批次合格价格观测.csv',
           '本批次发现审计.csv','本批次底册同名候选商品.csv','本批次底册同名候选审计.csv',
           '本批次原始价格审计.csv','本批次优惠规则明细.csv','本批次优惠字段缺口.csv','原价与普通优惠价统计.csv']
    for name in names:(snapshot/name).write_text('price\nNULL\n',encoding='utf-8-sig')
    module.publish_snapshot(snapshot,directory,dict(coverage_complete=False))
    assert worker.read_text(encoding='utf-8')=='{"status":"running"}'
    assert (directory/'全川啤酒观测.csv').read_bytes()==(snapshot/names[0]).read_bytes()
    assert json.loads((directory/'最新数据说明.json').read_text(encoding='utf-8'))['coverage_complete'] is False
    with pytest.raises(ValueError,match='under_project_result'):
        module.publish_snapshot(snapshot,tmp_path,dict(coverage_complete=False))
