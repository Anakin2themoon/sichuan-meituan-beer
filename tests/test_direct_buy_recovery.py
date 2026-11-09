from contextlib import nullcontext
import json
import pytest
from beer_system.direct_buy_ui import DirectBuyUI


@pytest.mark.parametrize('intent',[
    {'status':'opening_order_preview','target_id':'test'},
    {'status':'opening_product','target_id':'another-store'},
    {'status':'opening_product','target_id':'test','cart_add_clicked':True},
])
def test_recovery_rejects_unsafe_or_other_store_intent_before_device_session(tmp_path,monkeypatch,intent):
    monkeypatch.setenv('ANDROID_UDID','test-device')
    monkeypatch.setattr('beer_system.direct_buy_ui.device_lock',lambda _:nullcontext())
    monkeypatch.setattr('beer_system.direct_buy_ui.assert_device_allowed',lambda _:None)
    monkeypatch.setattr('beer_system.direct_buy_ui.webdriver.Remote',lambda *a,**k:pytest.fail('must not open device'))
    ui=DirectBuyUI(tmp_path/'store',{'target_id':'test','store':'test-store'},{},'entry',tmp_path/'journal')
    ui.intent_path.write_text(json.dumps(intent),encoding='utf-8')
    with pytest.raises(ValueError,match='interrupted_ui_requires_recovery'):ui.recover_interrupted_product_open()


def test_recovery_obeys_device_block_before_ui_access(tmp_path,monkeypatch):
    monkeypatch.setenv('ANDROID_UDID','test-device')
    monkeypatch.setattr('beer_system.direct_buy_ui.device_lock',lambda _:nullcontext())
    def blocked(_):raise RuntimeError('device_blocked_manual_review_required')
    monkeypatch.setattr('beer_system.direct_buy_ui.assert_device_allowed',blocked)
    monkeypatch.setattr('beer_system.direct_buy_ui.webdriver.Remote',lambda *a,**k:pytest.fail('blocked device must not open'))
    ui=DirectBuyUI(tmp_path/'store',{'target_id':'test','store':'test-store'},{},'entry',tmp_path/'journal')
    with pytest.raises(RuntimeError,match='device_blocked'):ui.recover_interrupted_product_open()
