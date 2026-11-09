"""Remove exactly the pilot-owned single unit; leave final empty-cart review held."""
import json
import os
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from appium import webdriver
from appium.options.android import UiAutomator2Options
from beer_system.device_lock import device_lock
from beer_system.device_gate import assert_device_allowed
from beer_system.live_address import FoodNativeAddressUI
from beer_system.item_transaction import ItemLedger, money
from beer_system.cart_breakdown import parse_cart_breakdown
import xml.etree.ElementTree as ET


def main():
    root=Path(__file__).resolve().parents[1]
    directory=Path(json.loads((root/'data/current_item_pilot.json').read_text(encoding='utf-8'))['directory'])
    ledger=ItemLedger(directory);state=ledger.read()
    if not state or state['status'] not in {'in_cart','quoted_needs_restore'}:
        raise ValueError('restore_requires_owned_verified_cart')
    device=os.environ['ANDROID_UDID']
    with device_lock(device):
        assert_device_allowed(device)
        driver=webdriver.Remote(os.getenv('APPIUM_URL','http://127.0.0.1:4723'),options=UiAutomator2Options().load_capabilities({
            'platformName':'Android','appium:automationName':'UiAutomator2','appium:udid':device,'appium:noReset':True}))
        try:
            driver.update_settings({'waitForIdleTimeout':2000})
            ui=FoodNativeAddressUI(driver,device,'12.68.402',capture_channel='flash')
            xml,meta=ui.snapshot('item_pilot_restore_readback')
            cart=parse_cart_breakdown(xml,ui.last_path.stem)
            identity=state['identity'];raw=cart['raw_cart_texts']
            if not all(v in raw for v in [identity['name'],'规格: '+identity['variant'],'(共1件商品)','1']):
                raise ValueError('cart_identity_changed_no_cleanup')
            if state.get('quote') and any(cart['amounts'][k]!=None and
                money(cart['amounts'][k])!=money(state['quote'][k]) for k in cart['amounts']):
                raise ValueError('cart_quote_changed_no_cleanup')
            tree=ET.fromstring(xml);parents={c:p for p in tree.iter() for c in p}
            # Observed cart counter: left minus group, middle quantity, right plus.
            # Only the group inside the unique current product row is eligible.
            counters=[]
            for node in tree.iter():
                if node.get('text')!='1':continue
                group=node
                for _ in range(3):group=parents.get(group)
                if group is None or len(group)!=3:continue
                ancestor=group
                while ancestor in parents and identity['name'] not in [x.get('text') for x in ancestor.iter()]:
                    ancestor=parents[ancestor]
                values=[x.get('text') for x in ancestor.iter()]
                if identity['name'] not in values or '规格: '+identity['variant'] not in values:continue
                if '商品总价' in values or '预估券后' in values:continue
                if [x.get('text') for x in group[1].iter() if x.get('text')]!=['1']:continue
                if any(x.get('text') for x in group[0].iter()):continue
                counters.append(group[0])
            if len(counters)!=1:raise ValueError('cart_minus_control_ambiguous')
            minus=counters[0]
            steps=[];node=minus
            while node in parents:
                parent=parents[node]
                same=[c for c in parent if c.tag==node.tag]
                steps.append(node.tag+'['+str(same.index(node)+1)+']')
                node=parent
            xpath='/'+node.tag+'/'+ '/'.join(reversed(steps))
            if len(driver.find_elements('xpath',xpath))!=1:raise ValueError('minus_not_unique')
            ledger.prepare_restore(identity,1,ui.last_path.stem,device_allowed=True)
            ui.mutate('xpath',xpath,'item_pilot_remove_owned_unit',meta['activity'])
            state=ledger.read();state['restore_after_capture']=ui.last_path.stem;ledger.save(state)
            print(json.dumps({'status':'restore_awaiting_empty_readback','capture':str(ui.last_path)},ensure_ascii=False))
        finally:
            driver.quit()


if __name__=='__main__':main()
