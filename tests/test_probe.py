from beer_system.probe import parse_xml_text, block_reason

def test_parse_accessibility_xml():
 xml='<hierarchy><node text="雪花啤酒" bounds="[0,0][20,20]" resource-id="name"/><node content-desc="¥9.9" bounds="[21,0][40,20]"/></hierarchy>'
 data=parse_xml_text(xml);assert len(data)==2 and data[1]['text']=='¥9.9'

def test_block_reason():assert block_reason('<x>请输入验证码</x>')=='验证码'
def test_clean_page_not_blocked():assert block_reason('<x>雪花啤酒价格</x>') is None


def test_native_network_error_code_is_a_device_gate_even_without_cloud_error_label():
 xml='<hierarchy><node resource-id="com.sankuai.meituan:id/txt_sub_info" text="(H403##Q9G83N#111134)" displayed="true"/></hierarchy>'
 assert block_reason(xml)=='platform_access_error_H403'
 assert block_reason(xml.replace('displayed="true"','displayed="false"')) is None
 assert block_reason(xml.replace('txt_sub_info','product_description')) is None
 assert block_reason(xml.replace('H403','H404')) is None


def test_known_access_error_view_decodes_vertical_h403_without_cloud_error_text():
 xml='<hierarchy><node resource-id="com.sankuai.meituan:id/child_error_code_view" text="H&#10;4&#10;0&#10;3&#10;#&#10;L303G#112" displayed="true"/></hierarchy>'
 assert block_reason(xml)=='platform_access_error_H403'
 assert block_reason(xml.replace('displayed="true"','displayed="false"')) is None
 assert block_reason(xml.replace('child_error_code_view','product_description')) is None
 assert block_reason(xml.replace('H&#10;4&#10;0&#10;3','H&#10;4&#10;0&#10;4')) is None


def test_vertical_error_capture_is_rejected_even_if_old_metadata_was_unblocked(tmp_path,monkeypatch):
 import pytest
 from test_food_live import make_capture
 from beer_system.evidence import read_capture
 xml='<hierarchy><node resource-id="com.sankuai.meituan:id/child_error_code_view" text="H&#10;4&#10;0&#10;3#test"/></hierarchy>'
 path=make_capture(tmp_path,monkeypatch,'vertical_error',xml,'alcohol_retail_main_home',
  'com.meituan.android.pt.homepage.activity.MainActivity','2026-11-07T09:11:00+08:00',channel='flash')
 with pytest.raises(ValueError,match='blocked_capture'):read_capture(path)


def test_vertical_error_snapshot_persists_stop_before_navigation(tmp_path,monkeypatch):
 import pytest
 import beer_system.live_address as live
 from beer_system.location_navigation import NavigationStop
 calls=[]
 class Driver:
  page_source='<hierarchy><node resource-id="com.sankuai.meituan:id/child_error_code_view" text="H&#10;4&#10;0&#10;3#test"/></hierarchy>'
  current_package='com.sankuai.meituan'
  current_activity='com.meituan.android.pt.homepage.activity.MainActivity'
  def save_screenshot(self,path):
   from pathlib import Path
   Path(path).write_bytes(b'\x89PNG\r\n\x1a\nsynthetic-contract');return True
 monkeypatch.setattr(live,'ROOT',tmp_path)
 monkeypatch.setattr(live,'mark_blocked',lambda *args:calls.append(args))
 ui=live.FoodNativeAddressUI(Driver(),'test-device','12.68.402',capture_channel='flash')
 with pytest.raises(NavigationStop) as stopped:ui.snapshot('preflight')
 assert stopped.value.status=='blocked' and stopped.value.reason=='platform_access_error_H403'
 assert len(calls)==1 and calls[0][:2]==('test-device','platform_access_error_H403')
