# 四川原生地址遍历设计与当前实现（2026-11-06）

## 当前增量：真实外卖适配器

`beer_system/live_address.py` 已实现 NativeAddressUI 的真实外卖适配，接入 NativeLocationNavigator；单次最多12次状态读取、16次动作，所有动作前检查设备停止记录、包名、版本和页面。只从真实搜索结果层读取公共地点，排除仍被XML标记可见的账号保存地址底层。输入框失焦后同名TextView与有焦点EditText均已实际取证；缺ID返回字符串null时按无ID处理，并要求输入框唯一。

城市列表中“最近访问”与“热门城市”可重复出现成都市，按实际“热门城市”同级区域定位，匹配不唯一停止。仅登记实际观察过的“成都→510100”与“北京→110100”，不自动推导其他市州简称。区域仍以原生结果的完整城市+区县地址校验。其他市州城市列表/简称尚未验证，未知情况进入needs_review。

已实测三个food公共点：

| 区县 | 原生地点 | 实际地址 |
|---|---|---|
| 锦江区 | 群光广场 | 成都市锦江区春熙路南段8号 |
| 武侯区 | 藏艺商场 | 成都市武侯区一环路南四段26号星盛商厦F1层 |
| 青羊区 | 西单商场(金沙店) | 成都市青羊区苏坡东路12号 |

每点都有独立原生POI、外卖地址回读和可配送目录凭据。全省基础计划仍为183目标/366渠道运行；目前仅3项food运行已确认，flash未确认，不启动省级循环。

~~~powershell
. ./scripts/use_toolchain.ps1
# 从正常外卖首页或原生地址搜索页开始；一次只处理一个区县：
.venv/Scripts/python.exe -m beer_system.cli navigate-food-address --district-code 510104 --query '成都市 锦江区 群光广场' --output data/address_pilot.json
# 使用刚取得的food确认ID，最多10页；默认3页，首次必须读到同一地址：
.venv/Scripts/python.exe -m beer_system.cli discover-food-directory --confirmation-id 实际确认ID --page-limit 3 --output data/directory_pilot.json
~~~

目录结果始终保留partial_unverified_end；当前容器到末端不等于全部目录结束。新任务遇地址栏折叠、确认超过15分钟、版本变化或定位歧义时停止并保留证据。遇验证或访问限制停止整个设备；不跨频道重试。下面“候选池无成功确认”等说明为此前历史记录。

## 目标和关键区别

以 config/sichuan_cities.json 和 183 县级字典为范围，遍历四川 21 市州、183 区县。先登记所有通过正常界面发现的门店，再在菜单中识别啤酒；不得用“啤酒搜索结果”代替门店底册。

城市被选中、公共地点被选中、某渠道可配送，是三个独立事实。主 App 地址不会自动视为闪购/外卖地址，更不能视为省级门店覆盖已完成。

## 遍历结构

省 → 市州 → 区县 → 候选地点查询 → 原生选择公共 POI → 地址回读 → flash/food 分别确认 → 商家目录发现 → 逐店菜单。

- 市州由行政字典驱动，包含自治州；不硬编码“成都”作为所有采样任务的默认城市。
- 区县按 city_code + district_code 归属，不能只按名称匹配，避免“市中区”等重名跨城市串点。
- 第一轮每区一个商业公共地点查询，共 183 个目标、366 个渠道任务。
- 第二轮可补住宅片区附近公共地点、广场等地标。三个查询类型全展开时是 549 个查询目标、1098 个渠道任务，**不是**549个已验证地址。
- 查询词如“成都市 锦江区 商场”仅是原生地点搜索输入，不是虚构的收货地址。
- 不新增收货人、手机号，不保存个人家庭地址；不修改 GPS，不使用隐藏跳转或私有接口。

## 城市与地点如何选择

优先通过 App 原生城市/地址界面确认当前城市，再搜索“市州全名 + 区县全名 + 地点类型”。

真实页面若使用“阿坝”“甘孜”等简称，必须从页面确认与行政市州的对应关系后登记 UI 别名。未知别名进入 needs_review，不能自动截断自治州名称后当作已匹配。

原生搜索返回的前最多5个候选组成采样池，每个候选必须有：
- 实际可见的地点名和完整街道地址；
- 能确认的市州与区县归属；
- 页面证据和稳定的本地键（市州+区县+地点名+实际地址）；
- 若平台 POI ID 未显示，留空，不能编造。

多个不同公共地点可按 UI 顺序选择一个作为首轮采样点；其他候选保留用于扩展。重复本地键对应不同地点内容属于身份歧义，停止选择。点击时必须能唯一定位到对应的地点行，不允许随意选择重名第一项。

## 地址确认状态机

| 状态 | 进入条件 | 后续 |
|---|---|---|
| planned | 已生成行政区搜索目标 | 打开原生地址界面 |
| selecting_city | 正在选择市州 | 回读城市后才能搜索 |
| searching_poi | 城市已确认 | 校验候选的市州、区县 |
| needs_review | 别名未知、区域不符、候选身份歧义、回读不一致 | 人工复核，不能跳过归属校验 |
| address_selected_delivery_unverified | 地点已选，但目标渠道未回读成功或配送状态未知 | 不能启动采集，保留缺口 |
| address_confirmed | 目标渠道地址回读吻合，且可配送页面有正面证据 | 才能计划商家发现 |
| blocked | 验证、访问限制、H403类受阻页面 | 停止整个设备的两渠道自动操作 |
| partial | 达到有限步骤上限 | 保存断点，不记作成功 |

空列表不等于“不可配送”；只有界面明确提示超配送范围才能记 no_service。网络错误、地址未知、渠道加载失败都必须保留未验证。

当前 NativeLocationNavigator 最多读取12次页面、检查5个候选。每次动作前检查安全阻断。Mock 成功返回 simulated_address_confirmed，绝不能升级成真实确认或写入真实价格。

## 持久化和恢复

已新增 SQLite 增量表：
- sampling_targets：行政区、候选查询类型、查询词，唯一 city+district+slot；
- sampling_runs：目标+渠道唯一；记录状态、已选位置、证据和原因；
- sampling_events：状态审计事件。

生成计划幂等，不创建虚构 locations，不向 UI Worker 投递自动任务。已有门店、价格及 fixture 数据保持不动。

真实运行时，一个 AVD 只有一个交互 Worker，城市间串行。成功、失败、未覆盖分别记录。设备出现安全阻断后不自动换城市、换渠道、重试或更换身份；必须人工恢复访问，并用新页面确认后才能明确恢复任务。

候选池、地址确认的真实 Appium adapter、确认后投递商家任务和正式租约队列仍待完成，不能把当前协议/Mock 称为全省地址自动遍历已通过。

## 本次真实 UI 证据

本地 data/captures 已实际证明：
1. 原生首页城市/地址入口可打开。
2. 可点击“城市/区县/商场等地点”进入原生搜索框。
3. 输入“成都市 锦江区 商场”，返回5条地点及完整“成都市锦江区…”地址。
4. 选择其中一个真实公共地点“群光广场”后，主首页显示“成都 · 群光广场”。
5. 进入闪购后仍显示“未知地址”，并出现 H403 和联系客服提示；**渠道配送未确认，未采到店铺或 SKU**。

已将这个 flash 试点运行记为 blocked。公共地点只登记 ui_selected_delivery_unverified。没有标记 address_confirmed，没有生成商家发现任务。

截图、XML、候选数据只留本机，不进交付 ZIP。UI 定位来自以上真实页面；其他城市和菜单页仍需取证。

## 操作与查看

~~~powershell
.venv/Scripts/python.exe -m beer_system.cli seed-sampling
.venv/Scripts/python.exe -m beer_system.cli sampling-plan --output data/sampling_plan.json
# 确需扩展时才增加查询类型，仍不会自动操作 App：
.venv/Scripts/python.exe -m beer_system.cli seed-sampling --slot commercial --slot residential --slot supplement
~~~

GET /api/v1/sampling/plan：按城市分组读取。
POST /api/v1/sampling/plan：传 slots 生成查询目标，不启动采集。
控制台“地址采样”：城市切换、区县查询、双渠道状态及缺口。

## 扩展顺序与验收

先完成成都三个公共地点的双渠道技术试点；再逐个市州验证原生城市/地点选择，按城市分组覆盖183区县的首轮有效地址；最后依据每新增位置带来的新增门店数量决定是否扩点。

验收必须分别报告：
- 生成查询任务数；
- 实际已选公共地点数；
- 各渠道已确认可配送地点数；
- 有真实有效采样点的区县数；
- 已发现门店与逐店完整菜单数；
- 啤酒 SKU 展示标价填充率。

以上不能替代“全平台所有四川店铺覆盖率”，后者因底册未知仍为空。

## 候选池已接入（2026-11-06后续）

已把真实原生搜索页的5个公共地点解析入候选池。表sampling_candidates登记地点，sampling_candidate_observations保留页面证据、渠道请求上下文和所属查询目标。它们不是有效配送地址，也不生成门店或价格。

~~~powershell
.venv/Scripts/python.exe -m beer_system.cli replay-poi --file data/captures/实际证据ID.xml --target-id 实际采样目标ID
~~~

只接受本地data/captures中带真实来源元信息、哈希和截图的地点结果页。App版本或页面阶段不匹配时拒绝。旧Windows换行保存差异只在能恢复并匹配采集原始SHA时兼容，原文件不改动。

GET /api/v1/sampling/candidates 可查看候选，meta.delivery_verified始终为false。只有之后完成目标渠道地址/配送回读，才有资格创建配送确认；当前没有这类成功记录。


