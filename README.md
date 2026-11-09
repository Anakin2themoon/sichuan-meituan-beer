# 四川美团啤酒价格采集系统 V3（Windows / Codex 交付包）

> **2026-11-09 启动与可靠性修订**：新增可配置模拟器启动、只读健康检查、直购/地址操作暂停保护及部分导航检查点轻量保存。可见模拟器已用GPU自动模式启动，日志确认RTX 4060 Ti；此结果仅证明启动成功，尚无真实采集速度对照。命令及回退规则见[完整采集手册第19节](docs/DIRECT_BUY_DEFAULT_STRATEGY.md)。采集仍暂停，启动模拟器不会解除H403门禁或自动续跑。

> **来源样例说明**：项目保留一份用户提供的成都“白酒”globalpage JSON作为结构fixture。它不是啤酒数据或覆盖证明；导入器只存入来源暂存区，不调用其中记录的API路径。分页缺失、SKU/店铺ID作用域和价格语义边界及啤酒搜索覆盖策略见[采集手册第20节](docs/DIRECT_BUY_DEFAULT_STRATEGY.md)。

> **2026-11-09 性能与准确度研究**：采集按用户要求保持暂停。基于历史日志与本机只读诊断的原因分析、模拟器对照方案、数据口径与分阶段优化见[采集可靠性研究](docs/COLLECTION_RELIABILITY_RESEARCH_20261109.md)。研究时设备离线，随后已完成模拟器启动验证，研究不代表已完成真实提速验证。离线复现：`python scripts/research_collection_bottlenecks.py`。

> **2026-11-09 现行统一规则**：执行前阅读[完整采集手册](docs/DIRECT_BUY_DEFAULT_STRATEGY.md)和[批次入口](docs/REGION_DETAIL_RUN.md)。用户已确认`成都大区商品观测.csv`没有问题，保留12列“完整＋待补”合并观测口径，真实缺失填NULL，完整报价与待补另表。
>
> 默认规格、数量1，点击立即购买，只查看订单预览；六金额对账、两次独立核验、安全返回后才能算完整。不加入购物车、不提交或支付订单。手册包含覆盖、去重、翻页、底栏保护、失败轮询、门禁恢复和CSV占用快照规则。
>
> 当前成都大区来源范围为780行、21市州，不是仅成都市601行。动态完成数、缺口和状态以实际进程、run.json及审计为准；阶段数据不能称大区全量。仅整理/阅读文档不启动采集。

下方早期进展和旧模式说明保留作项目历史背景；与现行手册冲突时，以现行手册为准。

2026-11-06 已通过GitHub搜索下载审查10个候选项目，并集成授权商家CSV和openatx/uiautomator2只读取证两项能力。U2与恢复后的Appium均已真实取证通过；尚无项目证明可直接获取全四川完整商家/SKU。见 [详细源码审查与接入结果](docs/GITHUB_PROJECT_REVIEW.md)、`config/github_integrations.json` 和控制台“开源集成”。

已接入 [Campfire商家采集项目](https://github.com/campfire-code/meituan-store-collector) 的商品CSV兼容桥接，支持授权商品导出进入独立观测区。该工具面向商家后台，不能替代全省消费者端门店发现；详见 [接入说明](docs/CAMPFIRE_INTEGRATION.md)。

最新进展（2026-11-06）：SDK/JDK/Appium/AVD 已在本机运行。外卖原生地址适配已确认成都3个区县的公共点，并登记9条商家记录（平台ID未暴露，非权威门店去重结果）。另已读取真实零售啤酒商品卡片5条、规格弹窗3份；频道与采样地址未确认，单列“零售待核实”，不进入正式SKU/价格统计。

闪购目前仍为未知地址/云端数据错误，用户已确认地址入口无法打开。没有重试循环。完整菜单、全部规格、成都3地址×双渠道及全省采集尚未通过；正式啤酒标价记录仍为0。详见 [阶段进度](docs/PROGRESS.md)、[真实能力报告](docs/FEASIBILITY_REPORT.md) 和 [四川原生地址遍历设计](docs/NATIVE_ADDRESS_TRAVERSAL.md)。

本次继续开发使用短路径 `H:/codex/meituan/sichuan-meituan-beer`。`scripts/run_console.ps1` 只启动本机真实来源控制台（默认8017），不自动操作App；原始截图、XML及本机运行数据不进交付ZIP。环境见 [当前环境状态](docs/ENVIRONMENT_20261106.md)；下方2026-11-05完成状态为历史记录。

> **真实完成状态（2026-11-07）**：模拟器/Appium已连接，已在正常美团页面完成部分公共地点原生地址确认、闪购酒类目录、商家搜索及逐店有界菜单读取。CSV包含价格隔离审计与地区证据链。**全省全部门店、完整分类及全部规格尚未验证，不能将阶段CSV称为全量；生产PostgreSQL尚未接入。** 最新运行记录见 `docs/PROGRESS.md` 和本机 `data/latest_liquor_catalogue.json`。
>
> 文件 `docs/系统详细设计_V3.md` 给出完整目标，`docs/CODEX_MASTER_PROMPT.md` 给出 Codex 继续开发的逐阶段命令与验收标准。此包不是“已爬到全四川数据”的声明。

## 目录

- `beer_system/app.py` — FastAPI + WebUI + 数据查询/任务/CSV
- `beer_system/store.py` — SQLite 数据、导入与去重
- `beer_system/normalizer.py` — 啤酒归类、规格/价格/销量解析
- `beer_system/probe.py` — 可选 Appium 读取真实 Android 控件树/截图
- `beer_system/worker.py` — 任务执行（只支持探针与 fixture；其余安全受阻）
- `static/*` — 本地离线中文控制台（无需 Node.js、CDN）
- `db/001_core_sqlite.sql` — SQLite MVP DDL
- `config/sichuan_cities.json` — 四川 21 市州；`config/sichuan_183_counties_2025.csv` — 全省 183 个县级区划（含来源 URL 与核对日期）
- `fixtures/synthetic_beer_cases.json` — 虚构的啤酒示例数据
- `fixtures/source_baijiu_chengdu.json` — 用户提供 9 条白酒记录；仅过滤测试
- `scripts/*.ps1` — Windows 初始化、启动、环境诊断
- `tests` — 自动测试

## Windows 11 最短运行流程（不需要手机，不需要模拟器）

在 PowerShell 进入解压后的项目目录：

```powershell
.\scripts\setup_windows.ps1
.\scripts\run_demo.ps1
```

浏览器打开 **http://127.0.0.1:8000** 。首次启动自动导入标注为 `synthetic` 的测试啤酒数据。所有演示商品名称含“示例/非真实”，不得用于实际市场价格分析。

等价跨平台命令（已有 Python 时）：

```powershell
python -m pip install -r requirements-dev.txt
python -m beer_system.cli seed-demo
python -m beer_system.cli serve
```

运行测试：

```powershell
python -m pytest -q
```

## API

- `GET /api/docs` — OpenAPI 文档
- `GET /api/v1/dashboard` / `/areas` / `/coverage`
- `GET /api/v1/shops` / `/products` / `/sales`
- `GET /api/v1/products/{sku_id}/prices`
- `GET /api/v1/jobs`、`POST /api/v1/jobs`、`POST /api/v1/jobs/run-one`
- `POST /api/v1/imports/json` — 导入用户可合法取得的 JSON（来源标注为 `user_import`）
- `GET /api/v1/exports/prices.csv` — CSV 快照（带 UTF-8 BOM，Excel 可打开）

API 中默认是否展示 `synthetic` 由 `BEER_MODE=demo|live` 控制，或使用 `?include_demo=true|false`。**正式报表必须 `include_demo=false`**，演示项不得进入正式统计。

## 可选：安装 Android 模拟器和 Appium 真界面探针

需要 Android Studio AVD、Android SDK、Java JDK、Node.js。推荐使用与服务器兼容的 Appium 驱动版本；当前官方兼容表：UiAutomator2 **5.0–8.7.3** 支持 Appium 3；9.0+ 要求 Appium 4。不要混用。

```powershell
npm install -g appium@3
appium driver install uiautomator2@8.7.3
appium driver doctor uiautomator2
adb devices -l
appium --address 127.0.0.1 --port 4723
```

另开 PowerShell：

```powershell
.\.venv\Scripts\python -m pip install 'Appium-Python-Client>=4,<7'
$env:FLASH_PACKAGE = '人工从 adb shell pm list packages 确认的真实包名'
$env:ANDROID_UDID = 'emulator-5554'
.\.venv\Scripts\python -m beer_system.cli probe --channel flash
```

探针抓取当前 App 的 UI XML 与截图，文件保存在本机 `data/captures`。真实包名、版本和控件选择器均来自本机实测证据，不会将用户账号或收货地址自动上传。

开始前须手动验证模拟器中 App 是否兼容、正常进入闪购/外卖页面；遇到验证码、安全验证、访问受限、账号异常时必须停止，不能绕过。

## 0.6.0 严格价格筛选与采集执行

0.6.0加入首购/新客/多件/领券等条件价格隔离、异常低价筛选、原价与优惠价成对导出，以及四川21市州的区县遍历与进度持久化。详见[价格规则与遍历命令](docs/STRICT_PRICE_AND_CITY_COLLECTION.md)。旧版数据包保留历史原始口径，清洗结果以新版 strict-v060 包为准。

0.5.0已改为成都酒类专营候选店优先，加入用户指定JSON字典的严格暂存、店铺筛选、闪购啤酒目录有界采集及成都数据包导出。真实首批为4个公共点、32页、38条去重展示记录（32条有金额），不是全成都全量。字段、口径、命令见[字典与成都首批数据](docs/SEARCH_DICTIONARY_AND_CHENGDU.md)。

已增加外卖菜单有界执行器、原生已选规格回读、报价核验、持久化单设备任务租约、控制台“采集执行”和数据库一致性备份。实际结果、命令与剩余缺口见[运行与验收](docs/RUNTIME_ACCEPTANCE.md)。完整菜单、全部规格、闪购地址及全四川全量尚未通过验收。

控制台不自动循环操作App。通过API/采集执行页创建任务，再用 `scripts/run_live.ps1 -Once` 执行一项；或用 `collect-current-menu --shop-id ... --confirmation-id ...` 读取当前目标店。啤酒条件报价与普通价分开查询、导出。

## 如何交给 Codex

1. 将此 ZIP 完整解压到 Git 工作区。
2. 打开 `docs/CODEX_MASTER_PROMPT.md`，将全文作为 Codex 的第一条任务。
3. 要求 Codex **先运行现有测试与 Demo**，不得推翻已实现的来源隔离和数据模型。
4. 基于你实际模拟器取得的 `page_source.xml`（人工清除敏感信息）开发两个渠道 selector，先跑成都 3 采样地址，再扩大覆盖。

> **来源复核记录（2026-11-07 09:14）**：发现首页竖排H403此前未识别，已停止本次设备采集并禁止自动重试，等待人工检查。历史31份地区上下文均需复核；最新CSV增加 `source_review_status` / `source_review_reasons`，原始商品和金额保留。此前41条仅通过价格规则，全部仍存在来源复核要求，不能当作已充分核实报价。历史包不回写，当前状态见本机设备门禁和最新CSV清单。

## 酒铺全部品类与省级CSV

`collect-city --product-scope all` 已增加显式“全部”目录选择。`collect-liquor-province` 顺序执行21市州并保存每市CSV检查点，遇验证全局停止；`export-liquor-catalogue --output <新目录>` 导出所有已取得的酒铺候选商品，包含非啤酒品类。主CSV排除条件/异常价格，剔除原文另存。完整命令和当前限制见[价格规则与市州遍历](docs/STRICT_PRICE_AND_CITY_COLLECTION.md)。可见推荐目录不代表完整逐店菜单，全四川全店铺全商品目标仍未完成。

真实地址上下文建立后，可按下面的顺序执行逐店读取（标识必须取自实际返回记录）：

```powershell
python -m beer_system.cli collect-flash-shops --city-context-id <实际上下文ID> --query 酒行 --page-limit 10 --output data/shops.json
python -m beer_system.cli open-flash-shop --city-context-id <实际上下文ID> --store-name '<当前可见完整店名>' --output data/store-entry.json
python -m beer_system.cli collect-flash-store-menu --session-id <实际会话ID> --traverse-categories --pages-per-category 4 --page-limit 60 --output data/store-menu.json
python -m beer_system.cli export-liquor-catalogue --output data/exports/<新的空目录>
```

菜单执行器只点击当前已显示分类并有限滚动；不会点击领券或购物车。分类选中态、真实末页、规格未确认时仍标记未完成。`latest_observed_products.csv` 是按采样点和展示店名整理的最新查看索引，未暴露SKU时仅按商品全名整理；`all_observed_liquor_products.csv` 保留全部观测。排除价格为空，原文保存在 `rejected_prices.csv`。`region_proofs.csv` 和 `search_navigation_proofs.csv` 保存地区核验依据；food城市证据不等于flash配送确认。

## 四川全省覆盖范围

已增加有界省级采集入口：`python -m beer_system.cli collect-province --city-code 510100 --channel food --target-limit 1` 默认只预览；加 `--execute` 才在当前正常外卖页面执行原生地址选择与最多3页目录读取。每批最多5个采样目标，任何验证或未核实页面立即停止，不自动重试。当前不含完整逐店菜单和全部SKU自动采集，闪购原生地址适配未完成。

`python -m beer_system.cli menu-backlog` 同步已发现门店的菜单核查清单。规格组合计划仅来自已观察到的选项，仍需逐项核实选中状态及展示价，不能作为已采集SKU。用户明确要求模拟器定位成都时可执行 `scripts/set_emulator_chengdu.ps1`；GPS设置本身不计入原生配送地址确认。

全国/四川行政区划数据必须有可核验的版本、行政代码、父子关系及来源。当前包包含 **21 市州 + 183 县级区划代码与名称**，区划资料按 2025-12-31 页面版本整理（来源 https://www.freetoolhouse.com/data-tool/city-code/510000000000-2 ，该站注明原始资料来自国家地名信息库）。**行政字典完整不代表已配置 183 个有效收货采样点，更不代表已采集全部店铺。** 数据上线前仍需对照官方行政区划源复核。

## 隐私与访问边界

- 不在应用中填入或保存美团账号密码、Cookie、令牌等敏感信息。
- 不绕过验证码、登录限制、设备校验、接口签名、访问拒绝。
- 不承诺获得隐藏销量、非公开后台订单。
- 含账号/地址的 XML、截图不加入 Git；使用前手动检查、清理。
- 服务默认监听 `127.0.0.1`；若未来公开远程访问，必须先加身份验证与 HTTPS。

省级批次现在默认在每个采样点的商家搜索后读取至多1家当前可见专营候选店、每店最多30页分类菜单，并核验返回搜索页；可用 `--menu-shop-limit 0..3` 和 `--menu-page-limit 1..60` 调整。菜单阶段会重新纳入仅做过搜索、尚无商品观测的区县。此为有界分批调度，**不代表其他门店已完成**；全部门店与全部规格仍需消费待办清单、核实末页及未暴露选项。


## 按门店底册执行全川啤酒采集

**全川新批次优先入口（2026-11-08）**：[共享区县发现与全底册补查执行说明](docs/FULL_WORKBOOK_RUN.md)。
调度先交错遍历21市州/183区县，再消费全部来源门店，避免初始覆盖反复卡在首家未匹配门店的全市遍历中。
商品CSV仍为12列v3契约，调度清单为schema_version=4；不把区县访问完成当成全部门店或全部规格完成。

固定执行手册：[四川省啤酒采集执行手册](docs/SICHUAN_BEER_COLLECTION_PLAYBOOK.md)。每次新批次先读该文件和主任务指令；手册区分可运行的离线输入规划器与尚未完成的底册实时调度器，包含完整门店名册、21市州/183区县补漏、规格参考匹配、严格价格规则、断点恢复和缺口验收。不要将离线计划或有限点位搜索报为全川全量完成。

## 按大区门店表执行批次

**2026-11-08 实现进度**：新批次已升级 schema_version=3，主表12列、缺失值NULL、合格价格另表、优惠明细和字段缺口清单已实现。
菜单证据中正常可见的满减/券广告仅记录为未核实规则，红包实际抵扣无结算证据时保持NULL；活动详情导航、结算场景与配对价格统计仍未实现。
全川来源表任务可用 `collect-region --file .\各大区门店分表.xlsx --all-regions --all-stores --execute`，显式纳入所有大区及未分配。
新批次拒绝恢复v2检查点；下方v2限制描述为历史说明，以此实现进度和实际 run.json 为准。

**最新策略设计 v3**：见 [商品优惠、满减、优惠券与红包统一策略](docs/PROMOTION_PRICE_STRATEGY.md)。
目标主表在原8列后新增 `product_discount,full_reduction_activity,coupon,red_packet_amount`，共12列；
缺失填 `NULL`，原价、商品普通优惠后价和最终优惠场景价分开统计。已匹配但缺价的商品保留在总览，合格报价另表输出。
满减规则、券面额和红包余额不能直接从每瓶价格中扣减。新策略已整合到主指令与全川手册，**代码目前仍是下述v2八列实现，新增优惠采集、NULL导出和场景统计尚待实现**。

详细规则和断点恢复命令见 [大区批次规则](docs/REGION_BATCH_RULES.md)。输入为根目录 `各大区门店分表.xlsx`，按表内大区、省市、完整店名匹配；支持只指定大区、自动遍历其表内城市。当前城市地址适配只支持四川，实时逐店入口仍是闪购菜单证据。

先预览，不操作设备：

```powershell
.\.venv\Scripts\python -m beer_system.cli region-plan --file .\各大区门店分表.xlsx --region 成都大区 --all-stores
```

执行该大区全部来源门店（原有 Appium/模拟器须正常）：

```powershell
. .\scripts\use_toolchain.ps1
.\.venv\Scripts\python -m beer_system.cli collect-region --file .\各大区门店分表.xlsx --region 成都大区 --all-stores --district-limit 20 --page-limit 10 --menu-page-limit 60 --retry-rounds 3 --retry-delay 15 --execute
```

不加 `--all-stores` 默认最多10家，支持 `--store-offset`；可附 `--province 四川省 --city 成都` 缩小范围。成都大区不等于成都市，未分配也不能遗漏。

结果自动放到项目根目录 `result/<大区-时间-批次>/`，不存在时创建；自定义 `--output` 必须位于 result 的新子目录。主表 `大区啤酒商品.csv` 严格8列：`province,city,sampling_location,store,name,price,original_price,sales`。仅输出有真实采样点、地区/店名匹配且两价通过现有筛选的报价；原价不倒推，明确两价相同时写相同值。首瓶0.1等条件/异常价格留在审计，不进入主表。

同时保存 `observations_audit.csv`、`待补采门店.csv`、`run.json` 和逐店快照。失败按轮次补查（默认含首次总共3次），次数耗尽保留待办；验证码、H403、未知设备/身份异常停止整个批次，不自动重试。恢复使用原命令、原输入/参数，补充 `--output .\result\实际批次目录 --resume`；不会解除设备门禁。源表哈希或配置不一致拒绝恢复。

完整菜单、全部SKU和配送圈外门店仍未验收，coverage_complete 始终为 false。逐店已有合格价只标记 observed_partial，不以流程结束宣称全部采完。
