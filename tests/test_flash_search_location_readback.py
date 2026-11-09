from contextlib import contextmanager
from pathlib import Path
import pytest
from beer_system.native_flash import bind_food_flash_search_readback


def setup_proof(monkeypatch,*,search_label='环贸ICD',directory_label='未知地址',age_minutes=2,device='test'):
    import beer_system.native_flash as module
    from beer_system.flash_shops import SEARCH_ACTIVITY,LOCATION_ID
    cfg=module.profile();written=[]
    home={'observed_at':'2026-11-08T10:00:00+08:00','device_id':'test'}
    base={'channel':'flash','device_id':'test','package':cfg['package_name'],'app_version':cfg['app_version']}
    directory='<hierarchy><node text="'+directory_label+'" resource-id="'+cfg['flash_address_id']+'"/></hierarchy>'
    search='<hierarchy><node text="'+search_label+'" resource-id="'+LOCATION_ID+'"/></hierarchy>'
    sources={'home':('',home),'directory':(directory,{**base,'stage':'native_food_flash_directory',
        'activity':cfg['directory_activity'],'observed_at':'2026-11-08T10:01:00+08:00'}),
        'search':(search,{**base,'device_id':device,'stage':'flash_picker_readback_search_results',
        'activity':SEARCH_ACTIVITY,'observed_at':f'2026-11-08T10:{age_minutes:02d}:00+08:00'})}
    monkeypatch.setattr(module,'read_capture',lambda p:sources[Path(p).stem])
    monkeypatch.setattr(module,'rows',lambda *a:[{'label':'环贸ICD','home_path':'home.xml'}])
    class DB:
        def execute(self,sql,args):written.append((sql,args))
    @contextmanager
    def connect():yield DB()
    monkeypatch.setattr(module,'connect',connect)
    monkeypatch.setattr(module,'register_capture',lambda *a:None)
    return written


def test_full_search_address_supplements_unknown_directory_but_not_delivery(monkeypatch):
    written=setup_proof(monkeypatch)
    result=bind_food_flash_search_readback('receipt',Path('directory.xml'),Path('search.xml'),'510100')
    assert result['location_label']=='环贸ICD' and result['directory_address_unknown']
    assert not result['delivery_verified']
    assert result['city_proof_basis']=='native_food_confirmation_and_flash_search_full_address'
    assert len(written)==2


@pytest.mark.parametrize('options',[{'search_label':'环贸'},{'directory_label':'其他地点'},
                                  {'age_minutes':16},{'device':'other'}])
def test_wrong_prefix_location_stale_or_other_device_cannot_bind(monkeypatch,options):
    written=setup_proof(monkeypatch,**options)
    with pytest.raises(ValueError):
        bind_food_flash_search_readback('receipt',Path('directory.xml'),Path('search.xml'),'510100')
    assert not written
