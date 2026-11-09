# 0.6.0 价格筛选与市州遍历

`price` 保存优惠/当前展示价，`original_price` 保存页面原价/划线价；明确无优惠的单一展示价，两字段相同。条件优惠缺少原价时不推断。剔除异常优惠时不以原价替换优惠价。

主数据排除：首瓶、首单、新客、会员、前N件、多件单价、领券、满减、换购等条件价；金额缺失或无效；低于1元；低于原价一折；原价小于优惠价；原价缺失。规则位于 `config/price_quality.json`，阈值为业务筛选标准，不能据此断言平台数据造假。条件价原文、两个价格和剔除原因保留在 `rejected_prices.csv`。通过规则仅代表未命中这些异常，不证明优惠对所有客户普遍有效。

控制台成都页面、JSON、CSV和数据包均使用同一筛选函数。原始证据保持不变；历史旧数据包不会自动改写，应使用新版 strict-v060 数据包。

## 市州与区县

```powershell
python -m beer_system.cli city-plan
python -m beer_system.cli collect-city --city-code 510100 --district-limit 20 --page-limit 12
python -m beer_system.cli collect-city --city-code 510100 --district-limit 20 --page-limit 12 --execute --output data/chengdu_district_collection_v060.json
```

默认只预览。执行时按区县选择公共地点，原生地址回读后核对主页面及闪购城市地址，有限读取名酒精酿下啤酒目录。持久化批次与逐区县阶段；已存在城市地址回读的区县默认跳过，`--include-covered` 可显式重采。遇验证或访问阻塞立即停止，不自动重试。城市字典支持四川21市州；其他城市布局与地址选择仍须实际验证。

每区县一个采样点、有限目录页不等于全区县商户全部可见；城市地址回读不等于闪购原生配送地址确认。当前没有完整商户总量、逐店全部规格或全部平台SKU的证明，`coverage_complete` 保持false。


## 全四川酒铺商品目标

新增 `--product-scope all` 会显式选择名酒精酿目录的“全部”，不再强制只选啤酒。沿用同一卡片证据解析，白酒、洋酒、其他商品也保留，不将非啤酒误删。目录推荐卡片仍不是逐店完整菜单。

```powershell
python -m beer_system.cli collect-city --city-code 510100 --product-scope all --district-limit 20 --page-limit 20 --execute --output data/chengdu_all_catalogue_run.json
python -m beer_system.cli collect-liquor-province --page-limit 20 --include-covered --execute --output data/sichuan_liquor_batch_new
python -m beer_system.cli export-liquor-catalogue --output data/exports/sichuan_liquor_new
```

省级入口默认遍历21市州，`--city-code` 可限定一市验证。每个城市保存区县阶段与CSV检查点；遇验证全局停止。默认预览不操作模拟器。不要与另一采集进程同时运行。

`sichuan_liquor_products.csv` 是已取得并通过价格规则的全部品类观测，包含城市、区县、渠道、店名、商品名、原价、优惠价、时间、证据ID。`rejected_prices.csv` 保留所有被筛掉的条件/异常价格。`coverage_manifest.json` 列出21市州逐市记录数和未完成项。它们不是已完成全省全商户全商品的证明。

原生城市选择已增加字母索引分支：热门城市仍用唯一热门条目，其他市州通过已观察到的“字母索引”和全名TextView条目选择，最多45次限定区域滚动；选择后仍需原生城市、POI完整市县和闪购地址链核对。字母映射不等于21市州实机验证完成。


### 原生页面适配记录

- 主页面可显示县区名，例如“新津区 · 公共地点”“金堂县 · 公共地点”，核对时必须该地点已有完整原生市县证明、且县区属于请求城市。大邑的“ 大邑 ”简称仅按已观察的明确代码映射处理。
- 跨市字母索引会打开第二层列表；仅识别有“当前定位城市”标记、城市全名资源ID和对应TextView的唯一滚动区域。原生列表同时包含县级地区，必须选择请求的市州全名，不能用首个字母匹配结果代替。
- 已观察的外卖优惠券弹窗可关闭，关闭入口受当前版本、弹窗双标记和唯一边界限制，不领取券或下单。


## 全商品清单与价格审计分离

`all_observed_liquor_products.csv` 包含全部已观察到的酒铺候选商品，包括价格被剔除的商品。后者 `price` 和 `price_raw` 留空，`price_status=excluded_see_price_audit`；不会把首瓶0.1当成可比较价格，也不会用原价顶替优惠价。原始条件金额和原因见 `rejected_prices.csv`。`sichuan_liquor_products.csv` 仍仅包含通过规则的价格观测。

`merchant_review.csv` 保存目录中超市、便利店、餐饮和店名无法判断的记录及分类，供复核，不混入酒铺主表。21市州覆盖清单同时区分这些记录与酒铺候选商品。

价格规则v2增加“到手价／预估”隔离。真实页面显示 `delivery` 编码对应“到手价”徽标，不能直接当成普适优惠。旧数据须按原始证据重处理，新导出包会记录规则版本。


## 自贡真实酒铺与菜单链

已正常搜索“酒行”，页面显式回读“华商国际城”，取得歪马送酒（都市森林店）、酒小二（自贡华商店）等店铺卡片。`flash_shop_discoveries` 保存店铺月售原文，不能把店铺月售当商品月售；`observed_shops.csv` 导出这些卡片，平台门店ID未暴露。

`flash_store_sessions` 仅允许从已登记的酒铺候选卡片进入，并严格核对门店完整名称、设备、版本及时间窗口。`flash_store_products` 保存对应门店全部已观察品类。`collect_store_pages` 只在目标商品列表内滚动，避开固定结算栏；最多60页，连续卡片重复或验证时停止。商品被裁切时出现的“买3罐¥...”等价格片段不当商品名。

当前只完成有限页面，不代表全店约400件商品已取齐，也未核实全部规格。无障碍文本没有暴露部分“到手价”图片徽标，因此菜单价格暂待图像条件核验，不能当作已核实的普通价格；全商品清单仍保留其名称，价格栏留空，原始金额及证据留在审计中。


## 店铺搜索、补采与检查点

全部品类的区县批次会在商品目录后重新核对当前地址，再正常搜索“酒行”，读取有限商家结果页。支持从正常商家搜索及搜索引导页返回地址入口；城市选择失败会停止该城市，不为每个区县重复同一次城市查找。字母列表最多45次滚动、单次地址适配最多60次操作；仍受版本、界面、验证码门槛限制。

全部品类补采只将已有商家搜索证据的区县视为本轮发现阶段已访问；仅存在旧啤酒目录/城市地址回读的区县仍保留待采。已访问不等于发现全部商家或取得全菜单。

`shop_menu_backlog.csv` 按城市、公共采样点和完整展示店名列出待查菜单；分店平台ID仍为空，店名分组不等于已确认唯一平台门店。数据库保存已暴露分类名称及待采状态，已出现分类不等于该分类已读完。闭店时段、配送起始时间属于状态，不作为店名。

本机可使用 Windows 中文OCR读取价格图片标签（`scripts/ocr_capture_windows.ps1`），输出只保存在 `data/ocr`。OCR阳性标签可供价格审计；OCR缺失标签不能证明价格普适，不能自动将待审金额恢复为合格价格。
