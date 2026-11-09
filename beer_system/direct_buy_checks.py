"""Two independent default-buy checks; one published row per store/product.

Unknowns are never a successful checkpoint. Rechecks replace the current row,
while immutable attempt files preserve every observed price and default choice.
"""
import hashlib
import json
from pathlib import Path
from .detail_region import atomic_json
from .region_collection import write_csv
from .item_transaction import HEADERS
from .order_preview import verify_preview_quote,compact


class DirectBuyChecks:
    def __init__(self,directory):
        self.directory=Path(directory);self.directory.mkdir(parents=True,exist_ok=True)

    def key(self,identity):
        return hashlib.sha256(json.dumps([identity['target_id'],compact(identity['name'])],ensure_ascii=False).encode()).hexdigest()

    def record(self,identity,check):
        key=self.key(identity);folder=self.directory/'products'/key;folder.mkdir(parents=True,exist_ok=True)
        state_path=folder/'state.json'
        state=json.loads(state_path.read_text(encoding='utf-8')) if state_path.exists() else {
            'identity':identity,'status':'pending','checks':[],'cart_add_clicked':False,'order_submitted':False,'payment_clicked':False}
        entry=check['entry_evidence_id']
        if any(c['entry_evidence_id']==entry for c in state['checks']):return state
        state['identity']=identity
        if check.get('cart_add_clicked') or check.get('order_submitted') or check.get('payment_clicked'):
            raise ValueError('direct_buy_check_used_disallowed_action')
        quote=check.get('quote');normalized=None
        if quote:
            if compact(quote['identity']['store'])!=compact(identity['store']) or compact(quote['identity']['name'])!=compact(identity['name']):
                raise ValueError('direct_buy_identity_mismatch')
            try:normalized=verify_preview_quote(quote)
            except ValueError as error:check={**check,'validation_error':str(error)}
        check={**check,'normalized_amounts':normalized}
        check['sampling_location']=identity.get('sampling_location')
        atomic_json(folder/(entry+'.json'),check);state['checks'].append(check)
        state['status']='pending_recheck';state.pop('record',None)
        if len(state['checks'])>=2:
            first,second=state['checks'][-2:]
            independent=(set(first.get('quote',{}).get('evidence_ids',[])).isdisjoint(
                         second.get('quote',{}).get('evidence_ids',[])))
            if (first.get('normalized_amounts') and normalized and independent
                and first['normalized_amounts']==normalized
                and first.get('sampling_location')==second.get('sampling_location')
                and first.get('default_options')==second.get('default_options')
                and second.get('default_options') is not None
                and first.get('return_baseline_verified') and second.get('return_baseline_verified')):
                state.update(status='verified_twice',record={**identity,**normalized,
                    'price_basis':'default_direct_buy_goods_net_before_order_submission',
                    'default_options':second['default_options'],'checks':2,'source':'live_ui'})
                if first.get('fresh_native_context_verified') and second.get('fresh_native_context_verified'):
                    state.pop('calibration_note',None)
        atomic_json(state_path,state);self.export();return state

    def export(self):
        states=[json.loads(p.read_text(encoding='utf-8')) for p in sorted((self.directory/'products').glob('*/state.json'))]
        records=[s['record'] for s in states if s['status']=='verified_twice' and not s.get('calibration_note')]
        paths={}
        paths['默认规格直购报价.csv']=write_csv(self.directory/'默认规格直购报价.csv',HEADERS,records,defer_locked=True)
        paths['金额流程标定报价.csv']=write_csv(self.directory/'金额流程标定报价.csv',HEADERS,
                  [s['record'] for s in states if s['status']=='verified_twice' and s.get('calibration_note')],defer_locked=True)
        pending=[]
        for state in states:
            if state['status']=='verified_twice':continue
            check=state['checks'][-1];quote=check.get('quote',{})
            pending.append({**state['identity'],**quote.get('amounts',{}),'status':state['status'],
                            'reason':check.get('validation_error') or check.get('reason') or 'awaiting_two_independent_matching_checks','checks':len(state['checks'])})
        paths['默认规格待复核.csv']=write_csv(self.directory/'默认规格待复核.csv',HEADERS+['status','reason','checks'],pending,defer_locked=True)
        atomic_json(self.directory/'默认规格检查审计.json',states)
        atomic_json(self.directory/'export_files.json',{name:{'path':str(path.relative_to(self.directory)),
            'deferred_replace':path!=self.directory/name} for name,path in paths.items()})
        return paths
