import json
import sqlite3
from pathlib import Path
import pytest
from test_food_live import chain,make_capture
from test_flash_alcohol import feed
from beer_system.food_live import confirm_food_location
from beer_system.native_flash import bind_food_flash
from beer_system.flash_alcohol import profile,record_flash_page
from beer_system.store import rows
from beer_system.liquor_catalogue import export_liquor_catalogue


def test_public_entry_never_starts_when_gate_is_blocked(monkeypatch):
    import beer_system.native_flash as module
    monkeypatch.setenv('ANDROID_UDID','test-device')
    def blocked(*a):raise RuntimeError('manual_review_required')
    monkeypatch.setattr(module,'assert_device_allowed',blocked)
    monkeypatch.setattr(module,'command',lambda *a:pytest.fail('Blocked device must not issue any command'))
    with pytest.raises(RuntimeError,match='manual_review_required'):module.open_public_service('flash')


def test_unobserved_service_uri_is_rejected_before_any_device_access(monkeypatch):
    import beer_system.native_flash as module
    monkeypatch.setattr(module,'profile',lambda:{'public_food_home_uri':'imeituan://unobserved/path'})
    monkeypatch.setattr(module,'command',lambda *a:pytest.fail('Unobserved route must not issue any command'))
    with pytest.raises(ValueError,match='uri_not_observed'):module.open_public_service('food')


def test_expired_campaign_recovery_never_matches_verification_or_other_pages():
    from beer_system.native_flash import expired_food_marketing_page
    xml='<hierarchy><node class="android.webkit.WebView" text="活动结束提示页"/></hierarchy>'
    metadata=dict(activity='com.meituan.android.knb.core.StandardKnbActivity')
    assert expired_food_marketing_page(xml,metadata)
    assert not expired_food_marketing_page(xml,dict(activity='unknown'))
    assert not expired_food_marketing_page(xml.replace('/>',' displayed="false"/>'),metadata)
    assert not expired_food_marketing_page(xml.replace('</hierarchy>','<node text="身份核实"/></hierarchy>'),metadata)


@pytest.mark.parametrize('origin',['food_home','main_home'])
def test_observed_native_food_entry_does_not_open_marketing_uri(tmp_path,monkeypatch,origin):
    from contextlib import nullcontext
    import beer_system.native_flash as module
    import beer_system.live_address as live
    from appium import webdriver
    cfg=module.profile();home=module.food_profile()['home_activity']
    state={'activity':home if origin=='food_home' else cfg['main_activity'],'mutations':0}
    class Driver:
        closed=False
        def update_settings(self,*a):pass
        def quit(self):self.closed=True
        def find_elements(self,*a):
            assert state['activity']==cfg['main_activity'];return [object()]
    driver=Driver()
    class UI:
        last_path=tmp_path/'read.xml'
        def __init__(self,*a,**kw):pass
        def snapshot(self,*a):return '<hierarchy/>',dict(activity=state['activity'])
        def mutate(self,*a):
            assert state['activity']==cfg['main_activity']
            state.update(activity=home,mutations=state['mutations']+1)
            return self.snapshot()
    monkeypatch.setenv('ANDROID_UDID','synthetic-test-device')
    monkeypatch.setattr(module,'device_lock',lambda *a:nullcontext())
    monkeypatch.setattr(module,'assert_device_allowed',lambda *a:None)
    monkeypatch.setattr(webdriver,'Remote',lambda *a,**kw:driver)
    monkeypatch.setattr(live,'FoodNativeAddressUI',UI)
    monkeypatch.setattr(module.time,'sleep',lambda *a:None)
    def command(args):
        assert 'dumpsys' in args,'Native home must not open the marketing URI'
        return dict(ok=True,output='versionName=12.68.402')
    monkeypatch.setattr(module,'command',command)
    result=module.open_public_service('food')
    assert result['status']=='food_home' and driver.closed
    assert state['mutations']==(1 if origin=='main_home' else 0)


@pytest.mark.parametrize('change',[None,'wrong_city','wrong_point','stale','wrong_device'])
def test_native_food_flash_proof_needs_no_main_but_retains_strict_city_point_device_window(tmp_path,monkeypatch,change):
    home,poi,location,target=chain(tmp_path,monkeypatch)
    receipt=confirm_food_location(home,poi,location,target)
    label=rows('SELECT label FROM locations WHERE id=?',(location,))[0]['label'];cfg=profile()
    stamp='2026-11-06T12:03:00+08:00' if change!='stale' else '2026-11-06T12:30:00+08:00'
    page=make_capture(tmp_path,monkeypatch,'native_flash',feed('别处' if change=='wrong_point' else label),
        'native_food_flash_directory',cfg['directory_activity'],stamp,channel='flash')
    if change=='wrong_device':
        m=json.loads(page.with_suffix('.json').read_text(encoding='utf-8'));m['device_id']='other'
        page.with_suffix('.json').write_text(json.dumps(m),encoding='utf-8')
    if change:
        with pytest.raises(ValueError):bind_food_flash(receipt['confirmation_id'],page,'510400' if change=='wrong_city' else '510100')
        assert not rows('SELECT * FROM flash_food_city_proofs')
    else:
        b=bind_food_flash(receipt['confirmation_id'],page,'510100')
        c=rows('SELECT * FROM flash_city_contexts')[0]
        assert c['main_evidence_id'] is None and not b['delivery_verified']
        assert c['region_basis']=='native_food_flash_address_chain'
        record_flash_page(b['city_context_id'],page)
        r=export_liquor_catalogue(tmp_path/'native-export')
        assert r['accepted_observations']==1 and r['price_rule_passed_observations_requiring_region_review']==0
        assert not rows("SELECT * FROM location_channel_confirmations WHERE channel='flash'")


@pytest.mark.parametrize('fail',[False,True])
def test_parent_migration_preserves_children_or_rolls_back_every_schema_change(tmp_path,monkeypatch,fail):
    import beer_system.native_context_migration as migration
    db=sqlite3.connect(tmp_path/'old.db');db.row_factory=sqlite3.Row
    db.executescript('''PRAGMA foreign_keys=ON;
        CREATE TABLE areas(code TEXT PRIMARY KEY);INSERT INTO areas VALUES('510100');
        CREATE TABLE evidence(id TEXT PRIMARY KEY);INSERT INTO evidence VALUES('main');INSERT INTO evidence VALUES('flash');
        CREATE TABLE location_channel_confirmations(id TEXT PRIMARY KEY);''')
    sql=(Path(__file__).resolve().parents[1]/'db/012_flash_city_observations_sqlite.sql').read_text(encoding='utf-8').split(';')[0]
    db.execute(sql)
    db.execute("INSERT INTO flash_city_contexts VALUES('c','510100','公共点','test','main','flash','time','visible_city_address_chain',0)")
    db.execute('CREATE TABLE children(id TEXT PRIMARY KEY,context_id TEXT REFERENCES flash_city_contexts(id))')
    db.execute("INSERT INTO children VALUES('child','c')");db.commit()
    if fail:
        folder=tmp_path/'db';folder.mkdir()
        script=(migration.ROOT/'db/020_native_food_flash_contexts.sql').read_text(encoding='utf-8')
        (folder/'020_native_food_flash_contexts.sql').write_text(script+'INSERT INTO missing_table VALUES(1);',encoding='utf-8')
        monkeypatch.setattr(migration,'ROOT',tmp_path)
        with pytest.raises(sqlite3.OperationalError):migration.upgrade_native_context(db)
    else:
        migration.upgrade_native_context(db);migration.upgrade_native_context(db)
    assert db.execute('SELECT COUNT(*) FROM flash_city_contexts').fetchone()[0]==1
    assert db.execute("SELECT context_id FROM children WHERE id='child'").fetchone()[0]=='c'
    assert list(db.execute('PRAGMA foreign_key_check'))==[]
    assert db.execute('PRAGMA foreign_keys').fetchone()[0]==1
    main=next(r for r in db.execute('PRAGMA table_info(flash_city_contexts)') if r['name']=='main_evidence_id')
    assert bool(main['notnull'])==fail
    assert len(list((tmp_path/'backups').glob('*.db')))==1
    db.close()
def test_native_food_picker_restoration_does_not_accept_errors_or_store_menu():
    from beer_system.native_flash import normal_native_food_picker
    from beer_system.food_live import profile
    cfg=profile();meta={'activity':cfg['poi_activity']}
    xml='<hierarchy><node resource-id="'+cfg['address_input_id']+'" text="'+cfg['address_placeholder']+'"/></hierarchy>'
    assert normal_native_food_picker(xml,meta)
    assert not normal_native_food_picker(xml,{'activity':'unknown'})
    assert not normal_native_food_picker('<hierarchy><node text="搜索店内商品"/></hierarchy>',meta)
    assert not normal_native_food_picker(xml.replace('</hierarchy>','<node text="身份核实"/></hierarchy>'),meta)

