"""Review exports from fresh sample journals only, never historical batches."""
import json
from pathlib import Path
from .item_transaction import HEADERS
from .region_collection import write_csv


def export_sample_review(directory):
    directory=Path(directory);products=[];progress=[]
    runs=[(path,json.loads(path.read_text(encoding='utf-8'))) for path in sorted(directory.glob('*/run.json'))]
    blocked_regions=[run['region'] for _,run in runs if run['status']=='blocked']
    for path,run in runs:
        complete=0;pending=0
        for source in sorted((path.parent/'direct_buy_default/products').glob('*/state.json')):
            state=json.loads(source.read_text(encoding='utf-8'))
            if state.get('calibration_note'):continue
            done=state['status']=='verified_twice';complete+=int(done);pending+=int(not done)
            check=state['checks'][-1];quote=check.get('quote',{})
            values=state.get('record') if done else {**state['identity'],**quote.get('amounts',{})}
            products.append({**values,'region':run['region'],'sample_status':'完整报价' if done else '待补',
                'reason':(None if done else check.get('validation_error') or check.get('reason') or 'awaiting_two_independent_matching_checks'),'checks':len(state['checks']),
                'evidence_ids':' | '.join(quote.get('evidence_ids',[check['entry_evidence_id']])),
                'manual_review':'待人工核对'})
        progress.append({'region':run['region'],'source_rows':run['scope']['stores'],
            'observed':complete+pending,'complete':complete,'pending':pending,'requested':run.get('sample_limit',5),
            'status':run['status'],'reason':run.get('reason') or
                ('not_started_due_to_device_gate:'+','.join(blocked_regions) if run['status']=='prepared' and blocked_regions else None),
            'directory':str(path.parent)})
    review=write_csv(directory/'各大区五条人工核对.csv',['region',*HEADERS,'sample_status','reason','checks','evidence_ids','manual_review'],products,defer_locked=True)
    status=write_csv(directory/'各大区样本进度.csv',['region','source_rows','requested','observed','complete','pending','status','reason','directory'],progress,defer_locked=True)
    from .detail_region import atomic_json
    from .store import now
    atomic_json(directory/'review_exports.json',{'review':str(review.relative_to(directory)),
        'progress':str(status.relative_to(directory)),'observed':len(products),'updated_at':now()})
    return {'review':str(review),'progress':str(status),'observed':len(products)}
