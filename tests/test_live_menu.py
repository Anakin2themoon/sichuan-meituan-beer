from pathlib import Path
import pytest
import beer_system.live_menu as module
from beer_system.location_navigation import NavigationStop
from test_menu_observations import menu_card


def xml(selected=False):
    suffix='已选中' if selected else '未选中'
    return '<hierarchy><android.widget.TextView text="示例店"/><androidx.recyclerview.widget.RecyclerView><android.widget.TextView text="饮品" content-desc="饮品  '+suffix+'"/></androidx.recyclerview.widget.RecyclerView>'+menu_card()+'</hierarchy>'


def test_category_catalogue_is_scoped_and_duplicate_labels_stop():
    assert module.visible_categories(xml())==['饮品']
    with pytest.raises(NavigationStop):
        module.visible_categories('<hierarchy/>')
    duplicate=xml().replace('</androidx.recyclerview.widget.RecyclerView>','<android.widget.TextView text="饮品" content-desc="饮品  未选中"/></androidx.recyclerview.widget.RecyclerView>')
    with pytest.raises(NavigationStop):module.visible_categories(duplicate)


class Element:
    id='synthetic-element'
    def __init__(self,driver):self.driver=driver
    def click(self):self.driver.selected=True;self.driver.clicks+=1
    def get_attribute(self,key):return 'true'


class Driver:
    def __init__(self):self.selected=False;self.clicks=0;self.scrolls=0
    def find_elements(self,by,value):
        if by=='xpath':return [Element(self)]
        if by=='accessibility id' and value=='饮品  '+('已选中' if self.selected else '未选中'):
            return [Element(self)]
        return []
    def execute_script(self,*args):self.scrolls+=1;return False


class UI:
    udid='synthetic-device'
    def __init__(self):self.driver=Driver();self.last_path=Path('synthetic.xml')
    def snapshot(self,stage):
        cfg=module.menu_profile()
        return xml(self.driver.selected),{'package':cfg['package_name'],'activity':cfg['menu_activity']}


@pytest.mark.parametrize('limit,expected_pages',[(1,1),(2,2)])
def test_bounded_live_adapter_retains_partial_and_never_cart_actions(monkeypatch,limit,expected_pages):
    monkeypatch.setattr(module,'rows',lambda *a:[{'name':'示例店'}])
    monkeypatch.setattr(module,'start_session',lambda *a:'synthetic-session')
    monkeypatch.setattr(module,'qualify_visible_offers',lambda *a:{'price_ids':[],'gaps':[]})
    monkeypatch.setattr(module,'save_session_progress',lambda *a,**kw:None)
    monkeypatch.setattr(module.time,'sleep',lambda _:None)
    ui=UI()
    result=module.ObservedFoodMenuEnumerator(ui,'s','c',page_limit=limit,action_limit=4).enumerate()
    assert result['status']=='partial' and not result['all_variants_verified']
    assert result['category_pages']['饮品']==expected_pages
    assert ui.driver.clicks==1
    assert result['actions']<=4


def test_guard_stops_before_mutation(monkeypatch):
    ui=UI();enumerator=module.ObservedFoodMenuEnumerator(ui,'s','c')
    def blocked(_):raise RuntimeError('device_blocked')
    monkeypatch.setattr(module,'assert_device_allowed',blocked)
    with pytest.raises(RuntimeError,match='device_blocked'):enumerator.choose('饮品')
    assert ui.driver.clicks==0 and ui.driver.scrolls==0


def test_lost_queue_lease_stops_before_ui_action():
    ui=UI()
    def expired():raise ValueError('task_lease_lost')
    ui.action_guard=expired
    enumerator=module.ObservedFoodMenuEnumerator(ui,'s','c')
    with pytest.raises(ValueError,match='task_lease_lost'):enumerator.choose('饮品')
    assert ui.driver.clicks==0 and ui.driver.scrolls==0
