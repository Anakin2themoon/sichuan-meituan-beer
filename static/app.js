const $=x=>document.querySelector(x);let view='dashboard';
const titles={dashboard:['省级总览','四川省 · 闪购与外卖 · 商品价格分析'],coverage:['区域覆盖','21 市州 · 183 县级区划目标'],shops:['店铺底册','已发现店铺、门店身份与检查状态'],products:['商品标价','每个门店 SKU 的当前展示价与历史'],sales:['销量标签','保留原文，不将“月售100+”视为精确销量'],jobs:['任务中心','创建探针与门店发现任务，观察阻塞'],reviews:['人工复核','品牌歧义和数据质量问题'],imports:['数据导入','导入合法获取的商品 JSON，保留数据来源'],system:['系统状态','可运行功能与真实采集门槛']};
let includeDemo=true;let selectedChannel='';let selectedSearch='';

titles.chengdu=['成都酒类数据','酒类专营候选店 · 排除餐饮和混合零售 · 啤酒观测'];
$('#nav [data-view="shops"]').insertAdjacentHTML('beforebegin','<button data-view="chengdu">◎ 成都酒类数据</button>');
async function drawChengdu(){
 const [r,plan]=await Promise.all([api('/chengdu-alcohol'),api('/collection/city-plan')]);const m=r.manifest;
 const rejection=x=>({exclusive_or_quantity_offer:'首购、限量或附条件优惠',abnormally_low_price:'低于最低金额',abnormal_discount_ratio:'折扣幅度异常',price_missing_or_invalid:'金额缺失或无效',original_price_missing:'原价缺失',original_below_discount_price:'原价低于优惠价',price_rules_not_reprocessed:'等待价格规则复核'}[x]||'待复核');
 const semantic=x=>({source_unspecified:'源数据未说明口径',quantity_limited_display:'前N件条件金额',multi_buy_unit_display:'买N件单件金额',surprise_display_unverified:'优惠展示，口径待核实',delivery_display_unverified:'展示口径待核实',display_semantics_unverified:'展示口径待核实',unresolved:'金额未完整显示'}[x]||'待核实');
 $('#content').innerHTML=panel('成都酒类专营候选店啤酒',`<div class="filter"><a href="/api/v1/exports/chengdu-alcohol.json">导出字典 JSON</a><a href="/api/v1/exports/chengdu-alcohol.csv">导出含来源 CSV</a><a href="/api/v1/schema/search-snapshot" target="_blank" rel="noopener noreferrer">输入字段规范</a></div><p class="section-note" style="padding:0 20px">全成都覆盖尚未完成。当前 ${m.candidate_beer_observations} 条候选啤酒观测，JSON内 ${m.exported_product_rows} 条去重展示记录；重复卡片按本次采样点折叠，不代表已核实唯一SKU。仅店名匹配不能证明全店只卖酒。未暴露的ID和图片留空，优惠或口径未知金额不计入普通标价。</p><p class="section-note" style="padding:0 20px">城市地址回读点：${safe(m.ui_city_readback_points.map(x=>x.location_label).join('、')||'暂无')}。这是可见城市地址证据，尚不是闪购原生配送确认。另有 ${m.unverified_retail_observations} 条零售观测未核实城市，单独保留。</p>`)
 +panel('啤酒观测明细',table(['店铺','商品','优惠价','原价','价格口径','SPU / SKU','采样点','时间'],[...r.observations].reverse().slice(0,200).map(x=>`<tr><td>${safe(x.store)}</td><td>${safe(x.name)}</td><td>${x.price===null?'—':'¥'+safe(x.price)}</td><td>${x.original_price===null?'—':'¥'+safe(x.original_price)}</td><td>${safe(semantic(x.price_semantics))}</td><td>${safe(x.spu_id||'—')} / ${safe(x.sku_id||'—')}</td><td>${safe(x.sampling_location||'源坐标声明')}</td><td>${safe(x.fetched_at)}</td></tr>`)))
 +panel('价格剔除审计',`<p class="section-note" style="padding:0 20px">${m.price_rejected_observations} 条观测已从主数据剔除。首购、新客、前N件、多件、领券及低于1元或低于原价一折的金额保留原文供复核。不会用原价代替优惠价。</p>`+table(['店铺','商品','剔除金额','原价','原因'],r.price_rejected.slice(-100).reverse().map(x=>`<tr><td>${safe(x.store)}</td><td>${safe(x.name)}</td><td>${safe(x.price??'—')}</td><td>${safe(x.original_price??'—')}</td><td>${safe(x.rejection_reasons.map(rejection).join('、'))}</td></tr>`)))
 +panel('四川市州遍历计划',table(['市州','区县目标','已有地址回读区县','最近批次'],plan.cities.map(x=>`<tr><td>${safe(x.name)}</td><td>${x.district_count}</td><td>${x.sampled_district_count}</td><td>${safe(x.last_run?.status||'未执行')}</td></tr>`)))
 +panel('筛选口径',`<div class="card-body"><p class="section-note">优先酒类连锁、烟酒商行、酒类专营、送酒店；排除餐厅、酒馆、酒吧、咖啡、超市和便利店。品牌店名可能没有分店信息，不能作为完整门店底册。输入示例中的9条白酒属于负样本，啤酒结果为0。每次搜索坐标只代表该次采样范围。</p></div>`);
}

titles.collection=['采集执行','任务租约、菜单检查点与价格证据'];
$('#nav [data-view="jobs"]').insertAdjacentHTML('beforebegin','<button data-view="collection">◎ 采集执行</button>');
async function drawCollection(){
 const [tasks,sessions,prices,backlog,variants,observations]=await Promise.all(['/collection/tasks','/collection/menu-sessions','/collection/qualified-prices','/collection/menu-backlog','/collection/variant-inspections','/collection/beer-observations'].map(p=>api(p)));
 const labels={queued:'排队',running:'执行中',partial:'部分完成',complete:'本项完成',needs_review:'待复核',blocked:'已停止',cancelled:'已取消'};
 backlog.data=backlog.data.filter(x=>x.alcohol_retail_candidate);
 const kinds={native_address:'原生地址确认',food_directory:'附近商家读取',food_menu:'逐店菜单读取'};
 const reasons={menu_page_budget:'本次页面预算已用完',menu_action_budget:'本次操作预算已用完',visible_category_container_end_only:'分类容器到达边界，完整性待核实',menu_shop_header_mismatch:'完整店名未能核对',menu_start_outside_fresh_location_window:'配送地址确认已过期',lease_expired_context_requires_review:'执行中断，需重新核对当前页面',categories_and_variants_unverified:'分类和规格尚未核实完整',menu_categories_still_clipped_or_unnamed:'分类文字未完整显示',no_supported_offer_cards:'当前布局尚不能可靠读取商品',repeated_category_view:'分类页面重复，完整性待核实'};
 const reason=x=>x?(reasons[x]||'需要核对页面，详见本地任务记录'):'—';
 const choices=x=>{try{return Object.entries(JSON.parse(x)).map(([k,v])=>({volume_ml:'单瓶容量（ml）',pack_count:'包装数量'}[k]||k)+'：'+v).join(' · ')}catch(e){return '待核实'}};
 $('#content').innerHTML=panel('逐店菜单采集',`<div class="filter"><select id="collectionShop">${backlog.data.map(x=>`<option value="${safe(x.id)}">${safe(x.shop_name)} · ${safe(x.location_label)}</option>`).join('')}</select><button class="primary" id="queueCurrentMenu">加入菜单任务</button><button class="btn-outline" id="executeCollection">执行下一项</button></div><p class="section-note" style="padding:0 20px">执行菜单前须正常打开对应门店，使用新近确认的配送地址。程序核对完整店名后读取有限页面，不加购或结算。中断任务保留检查点并转待复核；菜单部分读取不能代表全部规格已采齐。</p>`)
 +panel('执行队列',table(['任务','状态','执行次数','原因','操作'],tasks.data.map(x=>`<tr><td>${safe(kinds[x.kind]||'采集任务')}</td><td>${safe(labels[x.status]||x.status)}</td><td>${x.attempt_count}</td><td>${safe(reason(x.reason))}</td><td>${x.status==='queued'?`<button class="smallbtn" data-collection-cancel="${safe(x.id)}">取消</button>`:'—'}</td></tr>`)))
 +panel('菜单读取记录',table(['商家','采样点','状态','结束原因','最近更新'],sessions.data.map(x=>`<tr><td>${safe(x.shop_name)}</td><td>${safe(x.location_label)}</td><td>${safe(labels[x.status]||x.status)}</td><td>${safe(reason(x.reason))}</td><td>${safe(x.updated_at)}</td></tr>`)))
 +panel('规格回读记录',table(['门店','商品','页面已选规格','普通展示价','价格口径'],variants.data.map(x=>`<tr><td>${safe(x.shop_name)}</td><td>${safe(x.product_name)}</td><td>${safe(choices(x.selected_json))}</td><td>${x.display_price===null?'—':'¥'+safe(x.display_price)}</td><td>${x.price_semantics==='standard_display'?'普通展示价':'带优惠条件，保留原文'}</td></tr>`)))
 +panel('有证据的啤酒展示价',`<p class="section-note" style="padding:0 20px">以下为已核对的本地可见报价；平台SKU标识缺失时保留为空，不代表全店规格完整。</p>`+table(['门店','啤酒','展示价','规格依据','时间'],prices.data.map(x=>`<tr><td>${safe(x.shop_name)}</td><td>${safe(x.product_name_raw)}</td><td>¥${safe(x.current_price)}</td><td>${safe(choices(x.variant_json))}</td><td>${safe(x.observed_at)}</td></tr>`)))
 +panel('待核实啤酒报价',`<div class="filter"><a href="/api/v1/exports/beer-observations.csv">导出含价格口径的观测 CSV</a></div><p class="section-note" style="padding:0 20px">保留带优惠条件或规格不全的啤酒观测，不计入上面的已核实普通展示价。</p>`+table(['门店','啤酒','页面金额','价格口径','采样点'],observations.data.map(x=>`<tr><td>${safe(x.shop_name)}</td><td>${safe(x.product_name)}</td><td>${safe(x.primary_display_raw||'—')}</td><td>${x.price_semantics==='standard_display'?'普通展示，规格待核实':'优惠条件金额'}</td><td>${safe(x.location_label)}</td></tr>`)));
 $('#queueCurrentMenu').onclick=()=>action(async()=>{const x=backlog.data.find(x=>x.id===$('#collectionShop').value);if(!x)throw new Error('暂无可加入的真实门店');await api('/collection/tasks',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({kind:'food_menu',channel:x.channel,scope_key:'menu:'+x.shop_id+':'+x.confirmation_id,payload:{shop_id:x.shop_id,confirmation_id:x.confirmation_id,page_limit:10,action_limit:30}})});await drawCollection()});
 $('#executeCollection').onclick=()=>action(async()=>{const r=await api('/collection/run-one',{method:'POST'});alert(r.status==='idle'?'当前没有排队任务':('任务结果：'+(labels[r.status]||'待复核')+'；'+reason(r.reason||r.result?.reason)));await drawCollection()});
 document.querySelectorAll('[data-collection-cancel]').forEach(b=>b.onclick=()=>action(async()=>{await api('/collection/tasks/'+encodeURIComponent(b.dataset.collectionCancel)+'/cancel',{method:'POST'});await drawCollection()}));
}

async function updateDeviceNotice(){
 try{
  const state=await api('/system/device-state');
  if(state.stop_active){
   $('#warning').textContent='当前设备已停止自动操作：'+(state.reason||'等待人工复核')+'。已采集记录保留；人工处理并复核后才能恢复任务。';
  }else if(!includeDemo){
   $('#warning').textContent='当前显示真实来源记录；采样计划和可见菜单观测不等于全省采集完成。';
  }else{
   $('#warning').textContent='包含示例数据；示例商品并非真实美团采集结果，全省店铺覆盖率未知。';
  }
 }catch(e){}
}


titles.sampling=['原生地址采样','21 市州 → 183 区县 → 公共地点 → 双渠道确认'];
titles.integrations=['开源集成','已下载源码、固定版本和实际接入状态'];
$('#nav [data-view="system"]').insertAdjacentHTML('beforebegin','<button data-view="integrations">◇ 开源集成</button>');
async function drawIntegrations(){
 const r=await api('/system/integrations');
 const labels={integrated:'已接入部分能力',reference_only:'仅审查参考',excluded:'未采用'};
 $('#content').innerHTML=panel('GitHub 项目审查',`<p class="section-note" style="padding:0 20px">已审查 ${r.repositories.length} 个项目。已接入基础能力不等于全省采集完成；没有已验证的全四川完整商家底册或全部啤酒价格。</p>`+table(['项目','采用状态','已审查版本','许可文件','用途 / 缺口'],r.repositories.map(x=>`<tr><td><a href="${safe(x.url)}" target="_blank" rel="noopener noreferrer">${safe(x.repository)}</a></td><td>${safe(labels[x.status]||x.status)}</td><td>${safe(x.reviewed_commit.slice(0,12))}<br>${safe(x.commit_date)}</td><td>${safe(x.license_files.join(', ')||'未发现独立许可文件')}</td><td>${safe(x.assessment)}</td></tr>`)));
}
titles.retail=['零售待核实观测','可见商品与规格证据 · 频道和采样地址待确认'];
$('#nav [data-view="products"]').insertAdjacentHTML('afterend','<button data-view="retail">◇ 零售待核实</button>');
$('#nav [data-view="coverage"]').insertAdjacentHTML('afterend','<button data-view="sampling">◎ 地址采样</button>');
async function drawSampling(){
 const r=await api('/sampling/plan');
 const states={planned:'待选择地址',blocked:'受阻，等待人工处理',address_confirmed:'渠道地址已确认',needs_review:'待复核',address_selected_delivery_unverified:'已选地点，配送未确认',partial:'部分完成'};
 const slots={commercial:'商业公共地点',residential:'住宅片区公共地点',supplement:'补充公共地标'};
 $('#content').innerHTML=panel('四川原生地址采样计划',`<div class="filter"><select id="samplingCity">${r.city_groups.map(g=>`<option value="${safe(g.city_code)}">${safe(g.city_name)}</option>`).join('')}</select><button class="primary" id="seedSampling">生成基础采样计划</button></div><p class="section-note" style="padding:0 20px">按城市、区县逐个选择公共地点，再分别在闪购和外卖确认地址与可配送状态。生成计划不会启动 App。当前 ${r.run_count} 项，渠道地址已确认 ${r.ready_count} 项；门店总覆盖率未知。</p><div id="samplingRows"></div>`);
 function drawCity(){
  const g=r.city_groups.find(g=>g.city_code===$('#samplingCity').value);
  const grouped={};
  for(const row of g?.runs||[]){const key=row.district_code+'/'+row.slot;(grouped[key]??={...row,channels:{}}).channels[row.channel]=row;}
  $('#samplingRows').innerHTML=table(['区县','候选查询','采样类型','闪购','外卖','所选地点 / 缺口'],Object.values(grouped).map(x=>{
   const channels=['flash','food'].map(ch=>x.channels[ch]);
   const reason=channels.find(c=>c?.reason)?.reason||'';
   const label=channels.find(c=>c?.location_label)?.location_label||'尚未选定';
   const note=reason.includes('H403')?'平台页面显示 H403，等待人工处理':reason;
   return `<tr><td>${safe(x.district_name)}</td><td>${safe(x.query_text)}</td><td>${safe(slots[x.slot]||x.slot)}</td>${channels.map(c=>`<td>${safe(states[c?.status]||c?.status||'未计划')}</td>`).join('')}<td>${safe(label)}${note?'<br>'+safe(note):''}</td></tr>`;
  }));
 }
 $('#samplingCity').onchange=drawCity;
 $('#seedSampling').onclick=async()=>{await action(()=>api('/sampling/plan',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({slots:['commercial']})}));await drawSampling();};
 drawCity();
}

function safe(x){return String(x??'').replace(/[&<>"']/g,y=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[y]));}
async function drawRetail(){
 const r=await api('/retail-observations');
 const semantics={quantity_limited_display:'前N件优惠，条件价',standard_display:'可见价格，角色待核实',conditional_not_qualified:'券后或新客条件，未取标价',unresolved:'价格未读全'};
 $('#content').innerHTML=`<p class="section-note">${safe(r.meta.notice)} 规格选项可见不等于已确认平台 SKU；划线价及每罐单价原文分别保留。</p>`+(r.data.length?r.data.map(s=>panel(safe(s.shop_name_raw),`<p class="section-note" style="padding:0 20px">频道待确认 · 采样地址待确认 · 菜单部分观测 · ${safe(s.observed_at)}</p>`+table(['商品原文','可见金额','价格语义','其他价格原文','单价原文','商品月售原文','证据'],s.cards.map(c=>`<tr><td>${safe(c.product_name_raw)}</td><td>${money(c.display_price)}</td><td>${safe(semantics[c.price_semantics]||c.price_semantics)}${c.quantity_limit?'；前'+safe(c.quantity_limit)+safe(c.price_unit):''}</td><td>${safe(JSON.parse(c.secondary_prices_json).join(' / ')||'—')}</td><td>${safe(JSON.parse(c.unit_prices_json).join(' / ')||'—')}</td><td>${safe(c.sales_raw||'—')}</td><td>${safe(c.evidence_id)}</td></tr>`))+table(['规格弹窗商品','可见选项','价格原文','库存原文','规格核查','证据'],s.variants.map(v=>`<tr><td>${safe(v.product_name_raw)}</td><td>${safe(JSON.parse(v.groups_json).map(g=>g.name+'：'+g.options.join(' / ')).join('；'))}</td><td>${safe(v.display_price_raw||'—')}</td><td>${safe(v.stock_raw||'—')}</td><td>选中状态未在XML暴露；${v.all_options_visible?'选项数量吻合':'选项未读全'}</td><td>${safe(v.evidence_id)}</td></tr>`)))).join(''):'<div class="placeholder">暂无零售观测</div>');
}
function cTag(x){return `<span class="tag ${x==='food'?'food':''}">${x==='flash'?'闪购':x==='food'?'外卖':safe(x)}</span>`}
function status(x){const t={blocked:'受阻',queued:'排队',running:'执行中',done:'完成',cancelled:'已取消',unverified:'未验证',visible_beer:'有啤酒',unknown:'未知'};return `<span class="inline-status">${safe(t[x]||x||'未知')}</span>`}
function money(x){return x==null?'—':`¥${safe(x)}`}
function num(x){return (x??0).toLocaleString('zh-CN')}
async function api(path,opts){let r=await fetch('/api/v1'+path,opts);if(!r.ok){let t=await r.text();throw new Error(`HTTP ${r.status} ${t.slice(0,180)}`)}return r.json()}
function panel(title,body,sub=''){return `<div class="card"><div class="card-title"><strong>${title}</strong><small>${sub}</small></div>${body}</div>`}
function table(headers,data){if(!data.length)return `<div class="placeholder">暂无符合条件的记录。未采集并不代表价格或销量为 0。</div>`;return `<div class="tablebox"><table><thead><tr>${headers.map(h=>`<th>${h}</th>`).join('')}</tr></thead><tbody>${data.join('')}</tbody></table></div>`}
async function drawDashboard(){const r=await api(`/dashboard?include_demo=${includeDemo}`);let x=r.data;
const stats=[['发现门店',x.shops_seen,'仅本系统已发现'],['菜单已检查',x.shops_checked,'未完成菜单核验的店不计入'],['确认啤酒 SKU',x.beer_skus,'严格排除白酒/啤酒鸭'],['带标价 SKU',x.priced_skus,'展示价，不代表成交价'],['已登记啤酒商品门店',x.beer_shops,'待核实啤酒观测另列展示'],['待复核事项',x.open_reviews,'需要人工确认类别'],['采集阻塞任务',x.blocked_jobs,'页面未验证即停止'],['全省真实门店覆盖率','未知','无完整独立门店底册']];
let content=`<div class="stats">${stats.map(([n,v,foot])=>`<div class="stat"><div class="name">${n}</div><div class="big">${typeof v==='number'?num(v):v}</div><div class="foot">${foot}</div></div>`).join('')}</div>`;
let ch={flash:0,food:0};r.by_channel.forEach(z=>ch[z.channel]=z.beer_skus);
content+=`<div class="twocol">${panel('双渠道 SKU 数量',`<div class="card-body">${Object.entries(ch).map(([k,v])=>`<div class="bar"><span class="name">${k==='flash'?'美团闪购':'美团外卖'}</span><div class="track"><div class="fill" style="width:${Math.round(100*v/Math.max(1,...Object.values(ch)))}%"></div></div><span class="number">${v}</span></div>`).join('')}<p class="section-note">仅表示本数据库可见 SKU 数量，不是市场销量份额。</p></div>`) }${panel('数据可信度与当前限制',`<div class="card-body"><p class="section-note">● 示例商品不是美团实时数据<br>● 商品标价和原价分列保存<br>● 店铺月售、商品月售不得混用<br>● 部分页面已验证，完整菜单与全部规格待验收<br>● 尚无全省店铺完整总底册</p></div>`)}</div>`;
$('#content').innerHTML=content;}
async function drawCoverage(){const r=await api(`/coverage?include_demo=${includeDemo}`);$('#content').innerHTML=panel('四川 21 市州采样与门店发现',`<p class="section-note" style="padding:12px 20px 0">已载入 21 市州及 183 县级行政区代码，仍需为每个区县增加在美团 App 正常确认的可配送采样地址。这里的“发现门店”不是全省店铺覆盖率。</p>`+table(['市州','已登记采样点','发现门店','完整核查菜单','采集状态'],r.data.map(a=>`<tr><td>${safe(a.name)}</td><td>${a.locations}</td><td>${a.observed_shops}</td><td>${a.menu_completed}</td><td>${a.observed_shops?status('unknown'):'尚未覆盖'}</td></tr>`)));
}
async function drawShops(){const r=await api(`/shops?include_demo=${includeDemo}&channel=${selectedChannel}&q=${encodeURIComponent(selectedSearch)}`);$('#content').innerHTML=panel('店铺底册',filters()+table(['渠道','门店','地址','店铺标识可信度','啤酒状态','来源'],r.data.map(x=>`<tr><td>${cTag(x.channel)}</td><td>${safe(x.name)}</td><td>${safe(x.address||'未知')}</td><td>${safe(x.identity_confidence)}</td><td>${status(x.beer_status)}</td><td>${safe(x.origin)}</td></tr>`)),`当前 ${r.meta.total} 家`);bindFilters()}
function filters(){return `<div class="filter"><input id="q" placeholder="搜索店名 / 商品" value="${safe(selectedSearch)}"><select id="channel"><option value="">全部渠道</option><option value="flash" ${selectedChannel==='flash'?'selected':''}>闪购</option><option value="food" ${selectedChannel==='food'?'selected':''}>外卖</option></select><button class="primary" id="searchBtn">查询</button></div>`}
function bindFilters(){ $('#searchBtn').onclick=()=>{selectedChannel=$('#channel').value;selectedSearch=$('#q').value;render()};$('#q').onkeydown=e=>{if(e.key==='Enter')$('#searchBtn').click()}}
async function drawProducts(){const r=await api(`/products?include_demo=${includeDemo}&channel=${selectedChannel}&q=${encodeURIComponent(selectedSearch)}`);$('#content').innerHTML=panel('啤酒 SKU / 当前标价',filters()+table(['渠道','门店','商品名称','规格','展示价','折合 /500ml','销量展示','采集时间','价格历史'],r.data.map(x=>`<tr><td>${cTag(x.channel)}</td><td>${safe(x.shop_name)}</td><td>${safe(x.name)}</td><td>${x.volume_ml?x.volume_ml+'ml × '+(x.pack_count||'?'):'未知'}</td><td><b>${money(x.current_price)}</b></td><td>${money(x.price_per_500ml)}</td><td>${safe(x.sales_raw||'—')}</td><td>${safe(x.last_seen||'—')}</td><td><button class="smallbtn" data-sku="${safe(x.id)}">查看</button></td></tr>`)),`符合条件 ${r.meta.total} 条`);bindFilters();document.querySelectorAll('[data-sku]').forEach(b=>b.onclick=()=>showPrices(b.dataset.sku))}
async function showPrices(id){const r=await api(`/products/${encodeURIComponent(id)}/prices`);let lines=r.data.map(x=>`${x.observed_at} | ${x.current_price}元 | ${x.location_name||'未知地址'} | 来源${x.origin}`).join('\n');window.alert('价格历史（展示价，不是成交价）\n'+(lines||'暂无记录'))}
async function drawSales(){const r=await api(`/sales?include_demo=${includeDemo}`);$('#content').innerHTML=panel('销量原始展示标签',`<p class="section-note" style="padding:12px 20px 0">未知作用域的“月售”不被计入真实啤酒 SKU 销量；100+ 只保存下界 100。</p>`+table(['门店','商品','展示文案','作用域','精确值','下界','来源'],r.data.map(x=>`<tr><td>${safe(x.shop_name)}</td><td>${safe(x.product_name)}</td><td>${safe(x.raw_text)}</td><td>${safe(x.scope)}</td><td>${x.exact_value??'—'}</td><td>${x.lower_bound??'—'}</td><td>${safe(x.origin)}</td></tr>`)))}
async function drawJobs(){const r=await api('/jobs');$('#content').innerHTML=panel('采集任务',`<div class="filter"><select id="jobtype"><option value="UI_PROBE">UI 页面探针</option><option value="SHOP_DISCOVERY">全店发现（需要真实选择器）</option><option value="SHOP_MENU_FULL">全菜单核查（需要真实选择器）</option><option value="PRICE_REFRESH">价格复访（需要真实选择器）</option><option value="IMPORT_FIXTURE">测试白酒样本过滤</option></select><select id="jobchannel"><option value="flash">闪购</option><option value="food">外卖</option></select><button class="primary" id="newJob">创建任务</button><button class="btn-outline" id="runJob">执行下一项</button></div><p class="section-note" style="padding:0 20px">未验证美团真实页面时，自动门店采集任务会被阻止，以避免假抓取成功。执行 UI 探针前需安装模拟器和 Appium。</p>`+table(['任务类型','渠道','状态','创建时间','异常信息','操作'],r.data.map(x=>`<tr><td>${safe(x.job_type)}</td><td>${x.channel?cTag(x.channel):'—'}</td><td>${status(x.status)}</td><td>${safe(x.created_at)}</td><td>${safe(x.error||'—')}</td><td>${x.status==='queued'?`<button class="smallbtn" data-cancel="${x.id}">取消</button>`:'—'}</td></tr>`)));$('#newJob').onclick=async()=>{await action(async()=>{let r=await api('/jobs',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({job_type:$('#jobtype').value,channel:$('#jobchannel').value})});alert(r.reason||'已创建排队任务')});render()};$('#runJob').onclick=async()=>{await action(async()=>{const r=await api('/jobs/run-one',{method:'POST'});alert(JSON.stringify(r.data,null,2))});render()};document.querySelectorAll('[data-cancel]').forEach(b=>b.onclick=async()=>{await action(()=>api(`/jobs/${b.dataset.cancel}/cancel`,{method:'POST'}));render()})}
async function drawReviews(){const r=await api('/reviews');$('#content').innerHTML=panel('待人工复核',table(['问题类型','实体 ID','说明','状态','时间'],r.data.map(x=>`<tr><td>${safe(x.type)}</td><td>${safe(x.entity_id)}</td><td>${safe(x.reason)}</td><td>${status(x.status)}</td><td>${safe(x.created_at)}</td></tr>`)))}
async function drawImports(){ $('#content').innerHTML=panel('导入 JSON 文件',`<div class="card-body"><p class="section-note">选择包含 products 数组的 JSON 文件；上传仅到本机 127.0.0.1 服务，不会调用美团 API。白酒和非啤酒项被排除；品牌不明确的商品进入复核。导入来源统一标注 user_import，不能冒充实时平台采集。</p><input type="file" id="jsonFile" accept=".json,application/json"><button class="primary" id="uploadJson" style="margin-left:10px">解析并导入</button><pre id="importResult" style="white-space:pre-wrap;color:#6b7d92"></pre></div>`);$('#uploadJson').onclick=async()=>{let f=$('#jsonFile').files[0];if(!f){alert('请选择 JSON 文件');return}await action(async()=>{let payload=JSON.parse(await f.text());let result=await api('/imports/json',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({payload,origin:'user_import'})});$('#importResult').textContent=JSON.stringify(result.data,null,2)})}}
async function drawSystem(){const r=await api('/system/capabilities');let entries=Object.entries(r.implementation);$('#content').innerHTML=panel('能力清单',table(['模块','当前状态'],entries.map(([k,v])=>`<tr><td>${safe(k)}</td><td>${safe(v)}</td></tr>`)))+panel('部署与边界',`<div class="card-body"><p class="section-note">系统默认仅监听 <b>127.0.0.1:8000</b>，不开公网 API。真实 App 自动化必须人工配置 APK 包名并完成模拟器兼容性和 UI 探针测试。</p><p class="section-note">配置文件：<code>config/collector.example.yaml</code> 和 <code>config/selectors/*.example.yaml</code>。请勿提交个人登录信息、收货地址、XML 或截图到公开仓库。</p></div>`)}
async function action(fn){try{return await fn()}catch(e){alert(e.message)}}
async function render(){const [title,sub]=titles[view];$('#pageTitle').textContent=title;$('#pageSubtitle').textContent=sub;$('#exportBtn').href=`/api/v1/exports/prices.csv?include_demo=${includeDemo}`;$('#content').innerHTML='<div class="placeholder">正在读取本地数据库...</div>';try{await updateDeviceNotice();await ({dashboard:drawDashboard,coverage:drawCoverage,sampling:drawSampling,shops:drawShops,products:drawProducts,retail:drawRetail,sales:drawSales,jobs:drawJobs,reviews:drawReviews,imports:drawImports,system:drawSystem,integrations:drawIntegrations,collection:drawCollection,chengdu:drawChengdu}[view])()}catch(e){$('#content').innerHTML=`<div class="warning">${safe(e.message)}</div>`}}
$('#nav').onclick=e=>{const b=e.target.closest('[data-view]');if(!b)return;view=b.dataset.view;$('#nav').querySelectorAll('button').forEach(x=>x.classList.toggle('active',x===b));selectedSearch='';selectedChannel='';render()};$('#reloadBtn').onclick=render;$('#includeDemo').onchange=e=>{includeDemo=e.target.checked;render()};(async()=>{try{let r=await api('/health');includeDemo=r.mode==='demo';$('#includeDemo').checked=includeDemo;$('#modePill').textContent=r.mode==='demo'?'演示模式':'真实来源视图';}catch(e){}await render()})();
