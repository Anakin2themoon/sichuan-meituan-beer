import csv
import hashlib
import zipfile

import pytest

from beer_system.coverage_plan import build_plan


def inputs(tmp_path):
    stores = tmp_path / 'stores.csv'
    stores.write_text('省份,城市,加密ID,门店名称,渠道类型\n四川省,成都,001,某酒行（东店）,酒专营\n四川省,成都,002,某酒行(东店),酒专营\n其他省,成都,003,其他店,商超\n', encoding='gb18030')
    specs = tmp_path / 'specs.xlsx'
    with zipfile.ZipFile(specs, 'w') as z:
        z.writestr('xl/workbook.xml', '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="底表" r:id="r1"/></sheets></workbook>')
        z.writestr('xl/_rels/workbook.xml.rels', '<Relationships><Relationship Id="r1" Target="worksheets/sheet1.xml"/></Relationships>')
        def text_cell(address, value):
            return f'<c r="{address}" t="inlineStr"><is><t>{value}</t></is></c>'
        header = ''.join(text_cell(a, v) for a, v in zip(['A1','B1','C1','D1'], ['UPC码','商品名称','毫升','规格']))
        row2 = text_cell('A2', '001234') + text_cell('B2','某啤酒') + '<c r="C2"><v>500</v></c><c r="D2"><v>6</v></c>'
        row3 = text_cell('A3', '001234') + text_cell('B3','某啤酒') + '<c r="C3"><f>100+230</f><v>330</v></c><c r="D3"><v>1</v></c>'
        z.writestr('xl/worksheets/sheet1.xml', f'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row r="1">{header}</row><row r="2">{row2}</row><row r="3">{row3}</row></sheetData></worksheet>')
    return stores, specs


def test_plan_preserves_identity_conflicts_and_reference_provenance(tmp_path):
    stores, specs = inputs(tmp_path)
    before = [hashlib.sha256(p.read_bytes()).hexdigest() for p in (stores, specs)]
    out = tmp_path / 'run'
    result = build_plan(stores, specs, out)
    assert result['merchant_rows'] == 3
    assert result['normalized_name_collision_groups'] == 1
    assert result['merchant_rows_requiring_input_review'] == 1
    assert result['city_tasks'] == 21 and result['county_tasks'] == 183
    assert result['conflicting_upcs'] == 1
    assert result['reference_rows_with_formulas'] == 1
    assert result['reference_rows_with_volume'] == 2
    assert not result['live_collection_started']
    records = list(csv.DictReader((out / 'store_targets.csv').open(encoding='utf-8-sig')))
    assert records[0]['source_store_id'] == '001'
    assert records[0]['platform_shop_id'] == ''
    assert records[0]['district_code'] == ''
    assert records[0]['source_store_name'] == '某酒行（东店）'
    assert records[1]['source_store_name'] == '某酒行(东店)'
    assert records[2]['city_code'] == ''
    refs = list(csv.DictReader((out / 'spec_reference.csv').open(encoding='utf-8-sig')))
    assert refs[0]['upc_raw'] == '001234'
    assert refs[1]['formula_columns'] == 'C'
    assert before == [hashlib.sha256(p.read_bytes()).hexdigest() for p in (stores, specs)]
    with pytest.raises(FileExistsError):
        build_plan(stores, specs, out)
