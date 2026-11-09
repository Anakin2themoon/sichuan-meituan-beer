"""Build an evidence-checked single-item quote; no UI mutation and no export yet.

Usage: python scripts/item_pilot_quote.py --before <capture-id> --preview
<capture-id> --after <capture-id>. The current ledger must already own one unit.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from beer_system.settings import ROOT
from beer_system.evidence import read_capture
from beer_system.item_transaction import ItemLedger
from beer_system.cart_breakdown import verify_unavailable_coupon


def main():
    parser=argparse.ArgumentParser()
    for key in ['before','preview','after']:parser.add_argument('--'+key,required=True)
    args=parser.parse_args()
    directory=Path(json.loads((ROOT/'data/current_item_pilot.json').read_text(encoding='utf-8'))['directory'])
    run=json.loads((directory/'run.json').read_text(encoding='utf-8'));ledger=ItemLedger(directory)
    state=ledger.read()
    if not state or state['status']!='in_cart':raise ValueError('verified_owned_cart_required')
    identity=state['identity'];captures=ROOT/'data/captures'
    paths=[captures/(getattr(args,k)+'.xml') for k in ['before','preview','after']]
    breakdown=verify_unavailable_coupon(*paths,**identity)
    entry_id=run['store_session']['entry_evidence_id']
    entry_xml,entry_meta=read_capture(captures/(entry_id+'.xml'))
    if run['target']['store']!=identity['store'] or identity['store'] not in entry_xml:
        raise ValueError('source_store_full_name_mismatch')
    quote={**identity,**breakdown['amounts'],'amount_evidence':breakdown['amount_evidence'],
           'province':run['target']['province'],'city':'成都市' if run['target']['city']=='成都' else run['target']['city'],
           'sampling_location':run['flash_context']['location_label'],'target_id':run['target']['target_id'],
           'quantity':1,'source':'live_ui','price_basis':'estimated_goods_after_four_discounts',
           'identity_verified':True,'scenario_stable':True,
           'scenario_fingerprint':hashlib.sha256(json.dumps(breakdown['raw_cart_texts'],ensure_ascii=False).encode()).hexdigest(),
           'sales':None,'qualification_notes':breakdown['qualification_notes'],
           'conditions_raw':breakdown['raw_cart_texts'],'source_target':run['target'],
           'native_location_context':run['flash_context'],'store_entry_evidence':entry_id,
           'preview_scenario':{'capture_id':args.preview,'not_merged':True},'delivery_verified':False}
    quote['capture_provenance']={p.stem:read_capture(p)[1] for p in [*paths,captures/(entry_id+'.xml')]}
    # Preserve unknown product sales rather than copying the store sales.
    ledger.quote(quote)
    print(json.dumps({'status':ledger.read()['status'],'next':'restore_owned_unit_then_verify_empty'},ensure_ascii=False))


if __name__=='__main__':main()
