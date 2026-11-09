# 存储字典与成都酒类专营候选店数据

2026-11-06，版本0.5.0。用户给出的JSON是期望的存储格式，不是接口调用或授权来源。

## 字段约定

UI商品导出另加observation对象，逐条记录价格条件、采样点、时间及证据；避免单独拿JSON时把优惠金额误当普通价。

单次来源快照兼容用户给出的appid、api、keyword、province、city、latitude、longitude、fetched_at、module_count、product_count、products。商品保留name、store、price、original_price、sales、delivery、spu_id、sku_id、image。

| 字段 | 规则 |
|---|---|
| appid / api | 来源确实提供时保留。api只是路径声明，不触发网络请求。原生App页面无法提供的微信来源信息留空 |
| keyword | 原输入关键字保持原值；UI导出表示选中的啤酒筛选项，不是假定HTTP请求 |
| province / city | 输入按声明存档，成都主表限定四川省/成都或成都市；UI使用真实“成都·公共地点”到闪购同地点回读链 |
| latitude / longitude | 校验范围、保留输入值。UI未暴露具体坐标时留空，不用模拟器参考GPS冒充采样坐标 |
| fetched_at | 必须带时区，保留源时间；不能把导出时间当采集时间。多时间聚合留空，逐页JSON及CSV保留实际时间 |
| module_count | 原输入整数；UI没有模块数量时留空，不用店铺数或页数代替 |
| product_count | 导入时必须等于products长度；过滤/去重后的导出重新计数，原来源条数在清单保留 |
| price / original_price | 原输入保留十进制字符串，不经float。缺价为空而非0；UI优惠金额与普通价分开，无法确定第二金额的含义时仅保留secondary_prices_raw |
| spu_id / sku_id | 字符串或空，保留长数字及前导0；数值型ID拒绝，避免JavaScript精度损失。UI看不到时不生成平台ID |
| sales / delivery | 原文保留，不把月售100+变成精确销量，不猜店铺/月售作用域，不计算不存在的配送时间 |
| image | 输入保留http(s)引用，不自动下载。UI不能提供图片URL时为空 |

输入模型见beer_system/search_snapshot.py及config/search_snapshot.schema.json。此输入合同针对已归一化、字段已知的快照，不代表任意原始平台响应都具有这些路径。聚合UI报告允许未知公共字段为空，不冒充一次具有完整协议元数据的查询。

## 酒类店筛选

config/alcohol_retail_focus.json为可更新规则。优先酒类直供、烟酒商行、名酒专营、送酒店及已观察到的酒类连锁；排除餐厅、酒馆、酒吧、咖啡、便利店、超市。只有“精酿/啤酒屋”但零售属性不明时待复核。餐饮历史发现记录保留，但新菜单队列默认不再执行这类门店。

没有店铺经营类别字段时使用store名称，结果必须标candidate。不能据名字证明全店只卖酒。没有分店ID时，同品牌跨采样点不合并成一家实体门店。用户示例9条白酒与项目既有负样本一致，真实校验接收9条、啤酒0条、正式价格0条，origin=fixture，排除主表。

## 真实成都首批采集

已在金牛万达广场、群光广场、藏艺商场、西单商场(金沙店)各读取8页，共32页。原生切换公共地点后，读取主首页成都地点和闪购同名地点，建立visible_city_address_chain。闪购地址按钮仍未打开原生选择器，因此这是城市/地点可见证据，不提升为flash配送确认。

共144条闪购商品卡片观测；筛出56条酒类专营候选店啤酒观测，折叠同一采样会话中完全重复的展示卡片后导出38条，其中32条读到金额。出现8个候选店名称：700+酒类直供、京东酒世界、歪马送酒、酒农送酒、酒小二、酒百汇、醉麟送酒、锦樽酒仓。名称数量不是已核实的实体分店数量，38条也不是已核实唯一SKU数量。

金额保留surprise/delivery展示口径待核实、前N件、买N件单价等区别。不能把它们全当普通标价。SPU/SKU ID、图片URL和明确原价未暴露时为空。此前5条京东酒世界零售观测未确认城市，另列unverified_retail_beer.csv，不混入成都主表。

跨点执行的第一次群光搜索首条是外卖柜，名称回读截断后立即停止；根据已观察的结果增加“查询与候选名称完全一致时优先”的选择规则，再受控执行三个公共点。失败记录保留，完整地域与地址回读约束不变。没有反复重试验证或访问拒绝。

数据包路径为data/exports/chengdu-alcohol-20261106.zip。包内含：

- chengdu_beer_snapshot.json：按示例字段组织的聚合数据；不一致的公共时间/坐标留空。
- chengdu_beer_snapshots_by_page.json：按来源页分组的同结构数据，保留实际采集时间。
- chengdu_beer_observations.csv：56条观测及采样点、时间、价格口径、证据、身份缺口。
- coverage_manifest.json：来源、筛选数量、覆盖缺口和未核实项目。
- excluded_merchants.csv、filter_audit.csv：排除店铺与筛选决定。
- unverified_retail_beer.csv：5条未核实城市的历史零售观测。

这是成都4个公共点的首批观测，不是全成都所有门店、所有规格或普通标价全集。全成都门店全集未知，不能报告100%覆盖。

## 使用

```powershell
. ./scripts/use_toolchain.ps1
# 导入实际已取得的同结构JSON；字段进入来源暂存，不自动变成正式普通价
.venv/Scripts/python.exe -m beer_system.cli import-search-snapshot --file '<实际快照.json>'

# 生成新的空目录和旁边的ZIP；不覆盖历史报告
.venv/Scripts/python.exe -m beer_system.cli chengdu-alcohol-report --output data/exports/chengdu-new-report

# 正常打开闪购酒类目录，先以真实首页/闪购地址证据建立城市上下文
.venv/Scripts/python.exe -m beer_system.cli bind-flash-city --file '<main.xml>' --page-file '<flash.xml>'
.venv/Scripts/python.exe -m beer_system.cli collect-flash-alcohol --city-context-id '<刚建立的上下文ID>' --page-limit 8 --output data/flash_run.json

# 在1至4个此前已原生确认的成都公共点间有界运行；输入是本地location ID
.venv/Scripts/python.exe -m beer_system.cli collect-chengdu-alcohol --public-point-id '<地点ID>' --page-limit 8 --output data/chengdu_run.json
```

控制台“成都酒类数据”展示实际观测。API：GET /api/v1/chengdu-alcohol、/api/v1/schema/search-snapshot、/api/v1/exports/chengdu-alcohol.json、/api/v1/exports/chengdu-alcohol.csv。原有POST /api/v1/imports/json检测到appid/api字典时自动走严格暂存合同，不再丢掉图片、配送、外部ID和来源时间。
