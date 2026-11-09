"""Audit persisted sample evidence without operating the device or changing journals."""
import argparse
import json
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from beer_system.detail_region import atomic_json
from beer_system.store import now

AMOUNTS = ('original_price', 'price', 'product_discount', 'full_reduction_activity', 'coupon', 'red_packet_amount')


def audit(directory):
    directory = Path(directory)
    issues = []; regions = []; seen = set()
    for path in sorted(directory.glob('*/run.json')):
        run = json.loads(path.read_text(encoding='utf-8'))
        targets = {s['target']['target_id']: s['target'] for s in run['states']}
        observed = complete = pending = 0
        for product in (path.parent/'direct_buy_default/products').glob('*/state.json'):
            state = json.loads(product.read_text(encoding='utf-8'))
            if state.get('calibration_note'): continue
            identity = state['identity']; target = targets.get(identity['target_id'])
            key = (run['region'], identity['target_id'], ''.join(identity['name'].split()))
            errors = []
            if key in seen: errors.append('duplicate_product_identity')
            seen.add(key)
            if not target or any(identity.get(k) != target.get(k) for k in ('province','city','store')):
                errors.append('source_identity_mismatch')
            observed += 1
            done = state['status'] == 'verified_twice'; complete += int(done); pending += int(not done)
            checks = state.get('checks', [])
            if any(state.get(k) or any(c.get(k) for c in checks) for k in ('cart_add_clicked','order_submitted','payment_clicked')):
                errors.append('prohibited_action_recorded')
            if done:
                last = checks[-2:]
                if len(last) != 2 or len({c['entry_evidence_id'] for c in last}) != 2:
                    errors.append('independent_checks_missing')
                if any(not c.get('return_baseline_verified') for c in last): errors.append('empty_return_unverified')
                if not target or any(c.get('source_context', {}).get('city_code') != target.get('city_code') for c in last):
                    errors.append('check_city_mismatch')
                if len(last)==2 and (last[0].get('normalized_amounts') != last[1].get('normalized_amounts')
                    or last[0].get('default_options') != last[1].get('default_options')
                    or last[0].get('sampling_location') != last[1].get('sampling_location')):
                    errors.append('independent_checks_disagree')
                try:
                    amounts = {k: Decimal(state['record'][k]) for k in AMOUNTS}
                    if any({k: Decimal(c.get('normalized_amounts', {})[k]) for k in AMOUNTS} != amounts for c in last):
                        errors.append('published_record_differs_from_checks')
                    if amounts['original_price']-sum(amounts[k] for k in AMOUNTS[2:]) != amounts['price']:
                        errors.append('goods_amounts_do_not_reconcile')
                    if amounts['price'] < 1 or any(v < 0 for v in amounts.values()): errors.append('invalid_amount')
                except (KeyError, TypeError, InvalidOperation): errors.append('complete_record_missing_amount')
            if errors: issues.append({'region':run['region'],'store':identity['store'],'name':identity['name'],'errors':errors,'journal':str(product)})
        if observed > run.get('sample_limit', 5): issues.append({'region':run['region'],'errors':['sample_quota_exceeded']})
        regions.append({'region':run['region'],'status':run['status'],'observed':observed,'complete':complete,'pending':pending})
    result = {'updated_at':now(),'status':'issues_found' if issues else 'persisted_records_pass',
              'scope':'Persisted identity, duplicate, independent-check and goods arithmetic checks; not full coverage acceptance.',
              'regions':regions,'issues':issues}
    atomic_json(directory/'样本自检.json',result)
    return result


if __name__ == '__main__':
    if hasattr(sys.stdout,'reconfigure'): sys.stdout.reconfigure(encoding='utf-8')
    parser=argparse.ArgumentParser();parser.add_argument('--output',required=True)
    result=audit(parser.parse_args().output)
    print(json.dumps({'status':result['status'],'issues':len(result['issues']), 'observed':sum(r['observed'] for r in result['regions'])},ensure_ascii=False))
