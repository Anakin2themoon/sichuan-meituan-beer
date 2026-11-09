"""Offline diagnostics only: no Appium connection, click, login or collection."""
import json,re,sys
from math import ceil
from collections import Counter,defaultdict
from datetime import datetime
from pathlib import Path
from statistics import median
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from beer_system.settings import ROOT
from beer_system.store import now

def stats(values):
    values=sorted(values)
    return {'n':len(values),'p50':round(median(values),2),'p95':round(values[ceil(len(values)*.95)-1],2),
            'min':round(values[0],2),'max':round(values[-1],2)} if values else {'n':0}

def main():
    out=ROOT/'result/research-collection-20261109';out.mkdir(parents=True,exist_ok=True)
    cache={}
    def meta(evidence):
        if evidence not in cache:
            p=ROOT/'data/captures'/f'{evidence}.json'
            cache[evidence]=json.loads(p.read_text(encoding='utf-8')) if p.exists() else {}
        return cache[evidence]
    def instant(evidence):
        v=meta(evidence).get('observed_at')
        return datetime.fromisoformat(v) if v else None
    products=[];durations=defaultdict(list);reasons=Counter()
    for p in (ROOT/'result').rglob('direct_buy_default/products/*/state.json'):
        d=json.loads(p.read_text(encoding='utf-8'));checks=d.get('checks',[]);times=[]
        for c in checks:
            first=instant(c['entry_evidence_id']);last=instant(c.get('return_evidence_id'))
            valid=bool(c.get('normalized_amounts'))
            reason=c.get('validation_error') or c.get('reason')
            if reason:reasons[reason]+=1
            if first and last:
                seconds=(last-first).total_seconds()
                if seconds>=0:durations['valid_check' if valid else 'incomplete_check'].append(seconds);times.append((first,last))
        last_two=checks[-2:]
        wall=None
        if d['status']=='verified_twice' and len(last_two)==2:
            a=instant(last_two[0]['entry_evidence_id']);b=instant(last_two[-1].get('return_evidence_id'))
            if a and b:
                wall=(b-a).total_seconds();durations['last_two_complete_wall_seconds'].append(wall)
        products.append({'name':d['identity']['name'],'store':d['identity']['store'],'status':d['status'],
                         'checks':len(checks),'last_two_wall_seconds':wall})
    logs={}
    ansi=re.compile(r'\x1b\[[0-9;]*m')
    pattern=re.compile(r'\[HTTP\]\s+<--\s+(GET|POST|DELETE)\s+(\S+)\s+(\d+)\s+([\d.]+)\s+ms')
    for p in (ROOT/'data').glob('*appium*.log'):
        endpoints=defaultdict(list);status=Counter()
        with p.open(encoding='utf-8',errors='replace') as stream:
            for line in stream:
                m=pattern.search(ansi.sub('',line))
                if not m:continue
                method,path,code,ms=m.groups();status[code]+=1
                endpoint=re.sub(r'/session/[^/\s]+','/session/:id',path)
                endpoint=re.sub(r'/element/[^/\s]+','/element/:id',endpoint)
                endpoints[method+' '+endpoint].append(float(ms))
        if endpoints:
            logs[str(p.relative_to(ROOT))]={'http_status_counts':dict(status),
                'endpoints':{k:{**stats(v),'sum_seconds':round(sum(v)/1000,2)} for k,v in endpoints.items()}}
    regions=[]
    for p in (ROOT/'result/region-five-review-20261109').glob('*/run.json'):
        d=json.loads(p.read_text(encoding='utf-8'))
        attempts=[a for s in d['states'] for a in s.get('address_search_attempts',[])]
        regions.append({'region':d['region'],'status':d['status'],'source_rows':len(d['states']),
            'targets_attempted':sum(bool(s.get('attempts')) for s in d['states']),
            'address_attempts':len(attempts),'address_attempt_status':dict(Counter(a['status'] for a in attempts)),
            'target_statuses':dict(Counter(s['status'] for s in d['states'])),
            'observed':d.get('observed_item_rows',0),'complete':d.get('direct_verified_products',0),'pending':d.get('direct_pending_products',0)})
    captures=list((ROOT/'data/captures').glob('*.json'));stages=Counter();blocked=Counter()
    for p in captures:
        try:d=json.loads(p.read_text(encoding='utf-8'))
        except (ValueError,OSError):continue
        stages[d.get('stage','unknown')]+=1
        if d.get('blocked'):blocked[d.get('reason','unknown')]+=1
    total_bytes=sum(p.stat().st_size for p in (ROOT/'data/captures').iterdir() if p.is_file())
    result={'generated_at':now(),'scope':'Offline logs; wall times may include human/development interruptions; historical endpoints are not a controlled current benchmark.',
        'direct_products':products,'direct_status':dict(Counter(p['status'] for p in products)),
        'direct_duration_seconds':{k:stats(v) for k,v in durations.items()},'check_failure_reasons':dict(reasons),
        'sample_regions':regions,'appium_logs':logs,'captures':{'count':len(captures),'total_gib':round(total_bytes/1024**3,3),
            'top_stages':stages.most_common(15),'blocked_captures':dict(blocked)}}
    (out/'offline_bottlenecks.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:result[k] for k in ['direct_status','direct_duration_seconds','check_failure_reasons','captures']},ensure_ascii=False))
    for name,log in logs.items():
        print(name,json.dumps({k:v for k,v in log['endpoints'].items() if k in ['GET /session/:id/source','GET /session/:id/screenshot','POST /session','POST /session/:id/elements']},ensure_ascii=False))

if __name__=='__main__':
    if hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(encoding='utf-8')
    main()
