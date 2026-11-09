"""Offline, read-only input planning. This module never operates the emulator."""
import argparse
import csv
import hashlib
import json
import unicodedata
import zipfile
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from xml.etree import ElementTree as ET
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
NS = {'m': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}


def normalized(value):
    return ''.join(unicodedata.normalize('NFKC', value).split()).casefold()


def workbook_rows(path):
    """Read cached scalar values; never execute formulas, macros or links."""
    with zipfile.ZipFile(path) as archive:
        strings = []
        if 'xl/sharedStrings.xml' in archive.namelist():
            strings = [''.join(t.text or '' for t in item.findall('.//m:t', NS))
                       for item in ET.fromstring(archive.read('xl/sharedStrings.xml')).findall('m:si', NS)]
        relationships = {r.get('Id'): r.get('Target') for r in
                         ET.fromstring(archive.read('xl/_rels/workbook.xml.rels'))}
        sheets = ET.fromstring(archive.read('xl/workbook.xml')).find('m:sheets', NS)
        for sheet in sheets:
            target = relationships[sheet.get('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id')]
            member = target.lstrip('/') if target.startswith('/') else 'xl/' + target
            for row in ET.fromstring(archive.read(member)).findall('m:sheetData/m:row', NS):
                values, formulas = {}, []
                for cell in row:
                    address = cell.get('r', '')
                    column = ''.join(c for c in address if c.isalpha())
                    value_node = cell.find('m:v', NS)
                    value = value_node.text or '' if value_node is not None else ''
                    if cell.get('t') == 's':
                        value = strings[int(value)] if value else ''
                    elif cell.get('t') == 'inlineStr':
                        value = ''.join(t.text or '' for t in cell.findall('.//m:t', NS))
                    if cell.find('m:f', NS) is not None:
                        formulas.append(column)
                    if value:
                        values[column] = value
                if values or formulas:
                    yield sheet.get('name'), row.get('r'), values, formulas


def write_csv(path, records, fields):
    with path.open('x', encoding='utf-8-sig', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(records)


def build_plan(stores_path, specs_path, destination):
    stores_path, specs_path, destination = map(Path, (stores_path, specs_path, destination))
    if destination.exists():
        raise FileExistsError('Use a new run directory; existing plans are immutable')
    blobs = [p.read_bytes() for p in (stores_path, specs_path)]
    encoding = 'utf-8-sig'
    try:
        text = blobs[0].decode(encoding)
    except UnicodeDecodeError:
        encoding, text = 'gb18030', blobs[0].decode('gb18030')
    reader = csv.DictReader(text.splitlines())
    required = {'省份', '城市', '加密ID', '门店名称', '渠道类型'}
    if not required <= set(reader.fieldnames or []):
        raise ValueError('Missing required merchant columns')
    cities = json.loads((ROOT / 'config/sichuan_cities.json').read_text(encoding='utf-8'))
    aliases = {c['name']: c['code'] for c in cities}
    aliases.update({c['name'][:-1]: c['code'] for c in cities if c['name'].endswith('市')})
    names = {c['code']: c['name'] for c in cities}
    source_hash = hashlib.sha256(blobs[0]).hexdigest()
    stores, groups, identifiers = [], defaultdict(list), defaultdict(list)
    for line, row in enumerate(reader, 2):
        name, city = row['门店名称'], row['城市'].strip()
        province_ok = row['省份'].strip() in {'四川', '四川省'}
        code = aliases.get(city, '') if province_ok else ''
        record = dict(source_row=line, source_store_id=row['加密ID'],
                      source_id_namespace='provided_merchant_list_not_platform_id',
                      target_id=f'{source_hash[:12]}:{line}', province_raw=row['省份'],
                      city_raw=row['城市'], city_code=code, city_name=names.get(code, ''),
                      district_code='', district_evidence='', source_store_name=name,
                      observed_store_full_name='', platform_shop_id='', channel_type=row['渠道类型'],
                      source_chain=row.get('渠道', ''), name_match_key=normalized(name),
                      status='pending_identity' if code and name.strip() else 'input_review',
                      name_collision_group='', source_id_collision='',
                      address='', latitude='', longitude='')
        stores.append(record)
        groups[(code, normalized(name))].append(record)
        if row['加密ID'].strip():
            identifiers[row['加密ID']].append(record)
    collisions = [g for g in groups.values() if len(g) > 1]
    for index, group in enumerate(collisions, 1):
        for record in group:
            record['name_collision_group'] = f'name-review-{index}'
    for group in identifiers.values():
        if len(group) > 1:
            for record in group:
                record['source_id_collision'] = 'review'
    specs, headers, sheet_counts = [], {}, Counter()
    for sheet, line, values, formulas in workbook_rows(specs_path):
        sheet_counts[sheet] += 1
        if '商品名称' in values.values() and 'UPC码' in values.values():
            headers[sheet] = {v.strip(): k for k, v in values.items()}
            continue
        header = headers.get(sheet)
        if not header:
            continue
        def cell(label):
            return values.get(header.get(label, ''), '')
        if not cell('商品名称') and not cell('UPC码'):
            continue
        specs.append(dict(sheet=sheet, source_row=line, upc_raw=cell('UPC码'),
                          product_name=cell('商品名称'), unit_volume_ml_raw=cell('毫升') or cell('容量'),
                          pack_count_raw=cell('规格'), formula_columns='|'.join(formulas),
                          status='reference_only_not_observed_inventory', upc_conflict=''))
    by_upc = defaultdict(list)
    for record in specs:
        if record['upc_raw']:
            by_upc[record['upc_raw']].append(record)
    conflicting = set()
    for upc, group in by_upc.items():
        capacities = {r['unit_volume_ml_raw'] for r in group if r['unit_volume_ml_raw']}
        packs = {r['pack_count_raw'] for r in group if r['pack_count_raw']}
        if len(capacities) > 1 or len(packs) > 1:
            conflicting.add(upc)
            for record in group:
                record['upc_conflict'] = 'review'
    county_rows = list(csv.DictReader((ROOT / 'config/sichuan_183_counties_2025.csv').open(encoding='utf-8-sig')))
    counties = [dict(city_code=r['city_code'], city_name=names.get(r['city_code'], ''),
                     district_code=r['code'], district_name=r['name'],
                     point_status='pending_public_poi_verification', known_assigned_stores=0,
                     discovery_status='pending', menu_status='pending', source_url=r['source_url'],
                     source_as_of=r['source_as_of'], administrative_source_status='pending_official_review')
                for r in county_rows]
    city_counts = Counter(r['city_code'] for r in stores)
    city_tasks = [dict(city_code=c['code'], city_name=c['name'],
                       provided_store_rows=city_counts[c['code']],
                       county_count=sum(r['city_code'] == c['code'] for r in counties),
                       stores_missing_district=city_counts[c['code']], status='pending') for c in cities]
    manifest = dict(schema_version=1, created_at=datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(),
                    mode='offline_plan_only', live_collection_started=False,
                    inputs=[dict(path=str(p.resolve()), sha256=hashlib.sha256(b).hexdigest())
                            for p, b in zip((stores_path, specs_path), blobs)],
                    merchant_encoding=encoding, merchant_rows=len(stores),
                    unique_source_ids=len(identifiers), normalized_name_collision_groups=len(collisions),
                    merchant_rows_requiring_input_review=sum(r['status'] == 'input_review' for r in stores),
                    merchants_missing_district=len(stores), city_tasks=len(city_tasks), county_tasks=len(counties),
                    workbook_nonempty_rows=dict(sheet_counts), reference_rows=len(specs),
                    unique_reference_upcs=len(by_upc), conflicting_upcs=len(conflicting),
                    reference_rows_missing_upc=sum(not r['upc_raw'] for r in specs),
                    reference_rows_with_volume=sum(bool(r['unit_volume_ml_raw']) for r in specs),
                    reference_rows_with_pack=sum(bool(r['pack_count_raw']) for r in specs),
                    reference_rows_with_formulas=sum(bool(r['formula_columns']) for r in specs),
                    all_platform_coverage_proven=False,
                    execution_adapter_status='registry_driven_live_scheduler_not_implemented')
    destination.mkdir(parents=True)
    write_csv(destination / 'store_targets.csv', stores, list(stores[0]) if stores else ['target_id'])
    write_csv(destination / 'spec_reference.csv', specs, list(specs[0]) if specs else ['sheet', 'source_row'])
    write_csv(destination / 'city_tasks.csv', city_tasks, list(city_tasks[0]))
    write_csv(destination / 'county_tasks.csv', counties, list(counties[0]))
    write_csv(destination / 'identity_review.csv', [r for r in stores if r['name_collision_group'] or r['source_id_collision'] or r['status'] == 'input_review'], list(stores[0]) if stores else ['target_id'])
    (destination / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    return manifest


def main():
    parser = argparse.ArgumentParser(description='四川门店与规格离线计划；不会操作模拟器')
    parser.add_argument('--stores', required=True, type=Path)
    parser.add_argument('--specs', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(build_plan(args.stores, args.specs, args.output), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
