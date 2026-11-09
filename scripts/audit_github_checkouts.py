"""Inventory reviewed Git checkouts only. Does not import or execute their code."""
from pathlib import Path
import json
import subprocess

project=Path(__file__).resolve().parents[1]
root=project.parent/'vendor-review'
assessments=[
 ('campfire-code/meituan-store-collector','meituan-store-collector','integrated','merchant_product_csv','授权商家商品导出桥接，不能发现任意消费者门店'),
 ('openatx/uiautomator2','openatx__uiautomator2','integrated','readonly_ui_probe','3.7.1只读XML/PNG后端；不含省级采集业务'),
 ('Miscf/Meituan-Spider','Miscf__Meituan-Spider','reference_only','consumer_shop_metadata','旧版Appium，门店资料/人均金额，无独立LICENSE'),
 ('mudiyouyou/waimai-crawler','mudiyouyou__waimai-crawler','excluded','merchant_orders','商家订单及验证码识别依赖，不是商品标价'),
 ('qingfusheng/meituanwaimai_Crawler','qingfusheng__meituanwaimai_Crawler','excluded','browser_crawler','包含验证破解描述，不集成、不执行'),
 ('FayeWangCC/MeiTuanSpider','FayeWangCC__MeiTuanSpider','excluded','merchant_analytics','商家运营接口脚本，无全省消费者目录证据，无独立LICENSE'),
 ('2JumpSinA/waimai-ops-kit','2JumpSinA__waimai-ops-kit','reference_only','merchant_operations','医药/淘宝闪购商家经营分析，与消费者SKU源不同'),
 ('oscarka/meituan-cli','oscarka__meituan-cli','reference_only','consumer_ui_ordering','加购/结算与验证脚本；README称MIT但无独立LICENSE；菜单缺SKU/地址证据'),
 ('felix6328/competitor-app-inspector-mvp','felix6328__competitor-app-inspector-mvp','reference_only','app_journey_inspection','路径巡检非完整目录/菜单，无独立LICENSE'),
 ('ziyuxxs/retail-omnichannel-analysis','ziyuxxs__retail-omnichannel-analysis','reference_only','offline_analysis','分析Skill要求自备数据源；无独立LICENSE'),
]
records=[]
for repo,folder,status,scope,note in assessments:
    directory=root/folder
    def git(*args):
        return subprocess.check_output(['git','-C',str(directory),*args],text=True).strip()
    records.append({'repository':repo,'url':'https://github.com/'+repo,'reviewed_commit':git('rev-parse','HEAD'),
                    'commit_date':git('log','-1','--format=%cs'),'checkout_folder':folder,'status':status,
                    'scope':scope,'assessment':note,'checkout_scripts_executed':False,
                    'installed_distribution':'uiautomator2==3.7.1' if repo=='openatx/uiautomator2' else None,
                    'license_files':[p.name for p in directory.iterdir() if p.is_file() and p.name.lower().startswith(('license','copying'))]})
report={'reviewed_on':'2026-11-06','end_to_end_sichuan_verified':False,'repositories':records}
(project/'config'/'github_integrations.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'reviewed':len(records),'integrated':sum(r['status']=='integrated' for r in records)}))
