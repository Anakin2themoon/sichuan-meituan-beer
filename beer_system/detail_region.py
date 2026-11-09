"""Workbook-wide progress for complete per-item cart quotes, not menu adverts."""
import hashlib
import json
import csv
import time
from pathlib import Path
from collections import Counter
from .region_collection import load_targets, select_targets, catalog, write_csv
from .item_transaction import HEADERS
from .settings import ROOT
from .store import now


def atomic_json(path, value):
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')
    tmp.replace(path)


class DetailRegionRun:
    def __init__(self, directory):
        self.directory=Path(directory)
        self.path=self.directory/'run.json'
        self.data=json.loads(self.path.read_text(encoding='utf-8'))
        if self.data.get('workflow')!='region_complete_item_details_v1':
            raise ValueError('wrong_detail_region_workflow')

    @classmethod
    def create(cls, workbook, directory, region='成都大区'):
        selected=select_targets(load_targets(workbook),region=region)
        if not selected:raise ValueError('region_has_no_targets')
        directory=Path(directory).resolve()
        if not directory.is_relative_to((ROOT/'result').resolve()) or directory==(ROOT/'result').resolve():
            raise ValueError('detail_result_must_be_under_result')
        directory.mkdir(parents=True,exist_ok=False)
        data={'schema_version':1,'workflow':'region_complete_item_details_v1','region':region,
              'started_at':now(),'status':'prepared','auto_running':False,'worker_pid':None,
              'source_workbook':str(Path(workbook).resolve()),'source_sha256':selected[0]['source_sha256'],
              'scope':{'stores':len(selected),'cities':catalog(selected),'all_region_rows':True},
              'policy':'complete_current_item_and_restore_before_next',
              'current_target_id':None,'states':[{'target':t,'status':'pending','attempts':0,
                  'products':{},'menu_end_verified':False,'categories_end_verified':False,
                  'all_variants_verified':False,'reason':None} for t in selected]}
        atomic_json(directory/'run.json',data)
        result=cls(directory);result.save();return result

    def save_checkpoint(self):
        """Persist navigation/intent immediately without rebuilding derived CSVs."""
        counts=Counter(s['status'] for s in self.data['states'])
        self.data['counts']=dict(counts);self.data['updated_at']=now()
        self.data['completed_stores']=counts.get('complete',0)
        self.data['all_region_complete']=bool(self.data['states']) and counts.get('complete',0)==len(self.data['states'])
        self.data['views_dirty']=True
        atomic_json(self.path,self.data)

    def save(self):
        started=time.monotonic()
        direct_mode=self.data.get('active_collection_mode')=='direct_buy_default_v2'
        exports={}
        def export(name,fields,records):
            target=self.directory/name
            actual=write_csv(target,fields,records,defer_locked=True)
            exports[name]={'path':str(actual.relative_to(self.directory)),'deferred_replace':actual!=target}
            return actual
        self.save_checkpoint()
        export('门店覆盖进度.csv',
            ['target_id','region','province','city','store','source_row','status','attempts','reason',
             'menu_end_verified','categories_end_verified','all_variants_verified'],
            [{**s['target'],**{k:v for k,v in s.items() if k!='target'}} for s in self.data['states']])
        completed=[];audits=[]
        for path in sorted((self.directory/'stores').glob('*/completed_items/*.json')):
            state=json.loads(path.read_text(encoding='utf-8'))
            if state['status']!='complete' or not state['restore_verified']:raise ValueError('incomplete_archive')
            quote=state['quote'];completed.append(quote)
            audits.append({'item_transaction_id':state.get('item_transaction_id'),
                'target_id':quote['target_id'],'name':quote['name'],'variant':quote['variant'],
                'price_basis':quote['price_basis'],'quantity':quote['quantity'],
                'conditions':quote.get('conditions_raw',quote.get('conditions')),
                'restored_evidence':state['restored_evidence'],'amount_evidence':quote['amount_evidence']})
        export('历史购物车完整报价.csv' if direct_mode else '成都大区啤酒完整报价.csv',HEADERS,completed)
        atomic_json(self.directory/'规格与优惠条件审计.json',audits)
        self.data['complete_item_quotes']=len(completed)
        deferred=[]
        for path in sorted((self.directory/'stores').glob('*/deferred_items/*.json')):
            item=json.loads(path.read_text(encoding='utf-8'))
            if item.get('owned_quantity')!=0 or not item.get('restore_verified') or item['status']!='deferred_below_minimum':
                raise ValueError('unsafe_deferred_archive')
            record=item['deferred_record'];deferred.append(record)
            audits.append({'status':'deferred_below_minimum','item_transaction_id':item.get('item_transaction_id'),
                           'record':record,'restored_evidence':item['restored_evidence']})
        export('未达起送商品待补.csv',HEADERS+['target_id','variant','price_basis','minimum_order_gap','missing_fields','cart_evidence_id'],deferred)
        atomic_json(self.directory/'规格与优惠条件审计.json',audits)
        self.data['deferred_item_quotes']=len(deferred)
        export('历史购物车商品观测.csv' if direct_mode else '成都大区商品观测.csv',HEADERS,completed+deferred)
        self.data['observed_item_rows']=len(completed)+len(deferred)
        self.data['visited_stores_with_gaps']=self.data['counts'].get('visited_with_gaps',0)
        if direct_mode:
            from .direct_buy_checks import DirectBuyChecks
            journal=DirectBuyChecks(self.directory/'direct_buy_default');journal_paths=journal.export()
            states=[json.loads(p.read_text(encoding='utf-8')) for p in (journal.directory/'products').glob('*/state.json')]
            self.data['direct_verified_products']=sum(s['status']=='verified_twice' and not s.get('calibration_note') for s in states)
            self.data['direct_calibration_products']=sum(bool(s.get('calibration_note')) for s in states)
            self.data['direct_pending_products']=sum(s['status']!='verified_twice' for s in states)
            self.data['legacy_cart_item_quotes']=len(completed)
            self.data['legacy_deferred_item_quotes']=len(deferred)
            for name in ['默认规格直购报价.csv','默认规格待复核.csv','金额流程标定报价.csv']:
                with journal_paths[name].open(encoding='utf-8-sig',newline='') as handle:
                    reader=csv.DictReader(handle);export(name,reader.fieldnames,list(reader))
            # Standard batch filenames always describe the active strategy.
            # Keep the earlier all-variant cart phase as named history files.
            with journal_paths['默认规格直购报价.csv'].open(encoding='utf-8-sig',newline='') as handle:
                current=list(csv.DictReader(handle))
            with journal_paths['默认规格待复核.csv'].open(encoding='utf-8-sig',newline='') as handle:
                pending=list(csv.DictReader(handle))
            export('成都大区啤酒完整报价.csv',HEADERS,current)
            export('成都大区商品观测.csv',HEADERS,current+pending)
            self.data.update(complete_item_quotes=len(current),deferred_item_quotes=len(pending),
                             observed_item_rows=len(current)+len(pending))
            (self.directory/'结果说明.md').write_text(
                '# 当前直购批次结果\n\n'
                f'来源范围：{self.data["scope"]["stores"]}行；完整门店：{self.data["completed_stores"]}。'
                f'完整默认商品：{len(current)}；待补商品：{len(pending)}。\n\n'
                '`成都大区啤酒完整报价.csv`与`默认规格直购报价.csv`只含两次独立核验通过的默认规格报价。'
                'price为订单预览优惠后商品金额，排除配送和打包费；四项抵扣为当前账户场景金额，非所有用户保证成交价。\n\n'
                '`默认规格待复核.csv`保留缺项原因、检查次数及NULL，不算完整报价。'
                '`成都大区商品观测.csv`合并完整与待补；分析完整价格时应使用完整报价表。\n\n'
                '`历史购物车完整报价.csv`、`历史购物车商品观测.csv`及`未达起送商品待补.csv`属于历史加购阶段，'
                '不得计入本轮直购完成数。原始事务与证据保留。\n\n'
                'CSV被占用时输出带snapshot内容哈希的当前快照，run.json的export_files标明实际路径；'
                '后续保存会继续尝试更新主文件，不因派生CSV被占用而丢弃商品检查点。\n\n'
                '全范围完成以run.json的all_region_complete和门店覆盖进度为准，不能将阶段CSV称为780家全量。\n',
                encoding='utf-8')
        self.data['export_files']=exports
        self.data['pending_csv_replacements']=sum(e['deferred_replace'] for e in exports.values())
        self.data.update(views_dirty=False,last_export_at=now(),last_export_ms=round((time.monotonic()-started)*1000,2))
        atomic_json(self.path,self.data)

    def state(self, target_id):
        return next(s for s in self.data['states'] if s['target']['target_id']==target_id)

    def activate(self,target_id):
        active=self.data.get('current_target_id')
        if active and active!=target_id:
            prior=self.state(active)
            visited_with_gaps=(prior['status']=='visited_with_gaps' and prior.get('menu_end_verified')
                               and prior.get('categories_end_verified') and prior.get('all_variants_attempted'))
            unavailable=(prior['status']=='not_found' and prior.get('search_plan_exhausted')
                         and prior.get('address_search_attempts') and all(
                             a['status']=='searched_not_found' for a in prior['address_search_attempts']))
            sample_miss=bool(self.data.get('sample_limit') and prior['status']=='sample_search_miss' and prior.get('address_search_attempts'))
            if prior['status']!='complete' and not unavailable and not visited_with_gaps and not sample_miss:
                raise ValueError('unfinished_store_blocks_next')
        state=self.state(target_id)
        state.update(status='running',attempts=state['attempts']+1,reason=None)
        self.data.update(current_target_id=target_id,status='running',reason=None)
        self.save();return state

    def store_directory(self,target_id):
        return self.directory/'stores'/hashlib.sha256(target_id.encode()).hexdigest()[:24]

    def complete_store(self,target_id):
        state=self.state(target_id)
        if not all(state.get(k) for k in ['menu_end_verified','categories_end_verified','all_variants_verified']):
            raise ValueError('store_menu_or_variants_incomplete')
        if any(p['status']!='complete' for p in state['products'].values()):
            raise ValueError('incomplete_product_blocks_store')
        if self.data.get('active_collection_mode')=='direct_buy_default_v2':
            traversal=state.get('traversal',{})
            if (not traversal.get('sidebar_end_anchor') or any(not c.get('end_viewport_anchor')
                for c in traversal.get('categories',{}).values())):
                raise ValueError('menu_end_geometry_not_verified')
        state['status']='complete';self.save()

    def finish_store_pass(self,target_id):
        state=self.state(target_id)
        if not all(state.get(k) for k in ['menu_end_verified','categories_end_verified','all_variants_attempted']):
            raise ValueError('store_pass_not_finished')
        if any(p['status'] not in {'complete','collected_with_gaps'} for p in state['products'].values()):
            raise ValueError('unfinished_product_blocks_store_pass')
        state['status']='visited_with_gaps';self.save()
