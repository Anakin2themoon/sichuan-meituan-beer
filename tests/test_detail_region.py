import pytest
import json
from beer_system.detail_region import DetailRegionRun
from beer_system.settings import ROOT


def test_checkpoint_persists_intent_without_export(tmp_path,monkeypatch):
    import beer_system.detail_region as module
    run=DetailRegionRun.__new__(DetailRegionRun)
    run.directory=tmp_path;run.path=tmp_path/'run.json'
    run.data={'states':[{'target':{'target_id':'a'},'status':'running','navigation_intent':{'kind':'scroll'}}]}
    monkeypatch.setattr(module,'write_csv',lambda *a,**kw:pytest.fail('checkpoint must not export'))
    run.save_checkpoint()
    data=json.loads(run.path.read_text(encoding='utf-8'))
    assert data['states'][0]['navigation_intent']=={'kind':'scroll'}
    assert data['views_dirty'] is True and data['counts']=={'running':1}


def test_region_complete_requires_all_menu_and_variant_evidence(tmp_path,monkeypatch):
    monkeypatch.setattr('beer_system.detail_region.ROOT',tmp_path)
    targets=[dict(target_id='a',region='成都大区',province='四川省',city='成都',city_code='510100',store='甲店',source_sha256='test'),
             dict(target_id='b',region='成都大区',province='四川省',city='德阳',city_code='510600',store='乙店',source_sha256='test')]
    monkeypatch.setattr('beer_system.detail_region.load_targets',lambda p:targets)
    run=DetailRegionRun.create('test',tmp_path/'result'/'test')
    assert run.data['scope']['stores']==2 and len(run.data['scope']['cities'])==2
    run.activate('a')
    with pytest.raises(ValueError):run.activate('b')
    with pytest.raises(ValueError):run.complete_store('a')
    s=run.state('a');s.update(menu_end_verified=True,categories_end_verified=True,all_variants_verified=True)
    s['products']['incomplete']={'status':'pending'}
    with pytest.raises(ValueError):run.complete_store('a')
    s['products']['incomplete']['status']='complete';run.complete_store('a');run.activate('b')
    assert not run.data['all_region_complete'] and run.data['completed_stores']==1


def test_actual_business_region_includes_other_cities():
    from beer_system.region_collection import load_targets,select_targets
    workbook=ROOT/'各大区门店分表.xlsx'
    if not workbook.exists():pytest.skip('local workbook not packaged')
    targets=select_targets(load_targets(workbook),region='成都大区')
    assert len(targets)==780
    assert len({t['city_code'] for t in targets})==21
