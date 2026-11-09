# 数据结构逆向分析与四川啤酒采集设计

日期：2026-11-06。性质：设计与源码研究；未验证美团当前网络端点、未实现协议采集器，本次没有新增真实价格数据。

后续0.4.0已实现部分UI执行/规格回读与价格核验模块；实际范围和新增观测见[RUNTIME_ACCEPTANCE.md](RUNTIME_ACCEPTANCE.md)，本文未实现清单是方案编写时状态，不代表协议取数已接入。

## 1. 研究结论

逆向分析可以用于识别页面状态机、正常获得的数据结构、门店/商品/规格关联和价格语义。它本身不能证明能够取得全省数据。采用“来源接入、结构解析、业务核实、覆盖调度”四层分离设计，避免UI版本、网络结构变化或单个旧仓库失效牵连整套系统。

可接入来源：正常允许访问的页面、用户有权取得的响应样本或商品导出，以及获授权的数据接口。网络响应样本的取得权与批量请求权分别记录；有一个样本不等于允许重放请求。登录成功也不等于拥有全省接口授权。

不把私有签名破解、证书校验绕过、设备身份伪装、验证码绕过或访问拒绝后的自动换通道作为采集设计。遇到此类前置要求，该来源标记不可用并保留缺口；正常UI与授权导出仍可独立评估。

## 2. GitHub本次核查

通过GitHub连接器搜索“美团 爬虫”“meituan sku”“meituan reverse”，阅读下列README或源码。以下是本次读取的分支内容，链接未固定到提交；实际采用前须固定提交、核对许可和当前样本。没有执行上游代码。

| 项目 | 直接核查结果 | 设计采用点 |
|---|---|---|
| [Miscf/meiTuan](https://github.com/Miscf/meiTuan/blob/master/README.md) | README明确标注早已失效，历史方案涉及App参数生成 | 仅作为旧协议会失效的反例，不接入其签名/参数生成路径 |
| [Northxw/Meituan](https://github.com/Northxw/Meituan/blob/master/parse.py) | parse_json解析poiId、title、avgPrice、评分、评论数、地址；不是啤酒SKU | 参考解析器与采集器分离；avgPrice不得映射商品展示价 |
| [HANKAIluo/Meituan-spider](https://github.com/HANKAIluo/Meituan-spider/blob/master/README.md) | 酒店抓取，含队列和断点流程；目标不是外卖啤酒 | 仅参考任务分层思想，不采用验证模拟或代理规避 |
| [pwalan/MeiTuan](https://github.com/pwalan/MeiTuan/blob/master/README.md) | README描述Rational Rose课程逆向建模 | 不能视为已有协议取数实现 |
| [oscarka/meituan-cli](https://github.com/oscarka/meituan-cli/blob/main/README.md) | UIAutomator2界面控制，包含规格处理和下单流程 | 参考页面状态划分，不启用加购/结算；作者的防封禁描述不是实测保证 |
| [campfire-code/meituan-store-collector](https://github.com/campfire-code/meituan-store-collector/blob/main/README.md) | 商家版无障碍读取，README说明未在真实商家版验证，商品用名称作键 | 保留已有授权CSV桥；不能承担任意门店发现与同名多SKU身份 |

另核查了[Campfire ProductParser.kt](https://github.com/campfire-code/meituan-store-collector/blob/main/app/src/main/kotlin/com/campfire/storecollector/core/ProductParser.kt)：价格按卡片金额出现顺序解析，商品按名称记录。本项目需改用明确字段语义和规格身份，不能直接套用该假设。

本次候选中，没有验证出能够直接拉取四川全部门店及啤酒价格的现成方案。

## 3. 先建立样本研究台

优先选择一个当前可正常打开的成都啤酒商家。采集顺序为目录、门店主页、分类列表、商品卡片、商品详情、规格弹窗、选规格后的价格。外卖与闪购各自研究，消费者页与商家后台分开。

每份样本记录session_id、来源类型、App/页面版本、频道、原生地点确认、页面类型、门店上下文、采集时间、哈希和相关前后样本ID。原始截图/XML/响应只在本机受控目录保存，不进入源码或交付包。

网页仅在实际正常可访问时使用其可见DOM和正常提供的页面状态数据。若正常浏览器开发工具或授权数据提供方能够提供响应，导入脱敏响应进行离线研究。当前Android消费者App是否可正常取得网络响应尚未验证；不能先假定抓包成功，更不能为获得响应关闭安全校验。

样本只保留商品、门店和配送上下文所需内容。Cookie、Authorization、token、登录标识、私人收货地址、用户订单不进入研究数据集。仅删除请求头不够，还需检查URL参数及响应正文。未知结构先隔离，不能直接导出。

## 4. 用对照实验识别数据模型

每次只改变一个正常页面选择，保留前后证据：

| 实验 | 要识别的关联 | 不得直接下的结论 |
|---|---|---|
| 同店切分类 | 分类ID、商品列表、分页或加载行为 | 首屏等于全分类 |
| 同商品切容量/包装 | 商品SPU与实际SKU、选项联动 | 所有选项笛卡尔积均合法 |
| 同规格切温度 | 温度是销售规格还是普通附加项 | 温度变化必然生成不同平台SKU |
| 同店切公共采样地点 | 可配送性、展示条件、价格差异 | 一个地点价格代表全省 |
| 同商品带促销标签 | 展示价、原价、券后、数量门槛 | 首个数字就是普通售价 |
| 继续加载下一页 | 续页游标/页码、重复项、结束证据 | 空页就是全店无商品 |

对正常得到的JSON建立字段字典，记录JSON路径、类型、币种/单位、可空性、候选含义、验证实验和证据。字段名含price只表示候选含义；金额单位必须经页面对照确认，不能统一除100。

## 5. 四类来源适配器

所有适配器输出统一ObservationEnvelope，不直接写合格价格表。

1. UIAdapter：扩展现有live_address、live_food_discovery、menu_observations与retail_observations。负责原生地点、页面状态与可见数据。
2. PageStateAdapter：解析正常页面提供的DOM/初始化状态。仅在实测页面存在时启用，当前没有已验证的美团页面状态源。
3. ResponseImportAdapter：读取已脱敏、获授权取得的响应文件，离线推断/验证schema。离线回放不发送任何网络请求。
4. AuthorizedAPIAdapter：只有存在明确接口使用授权、范围和限额时实现主动请求；采用正常凭据管理，不从App提取或伪造认证材料。当前没有已验证来源。

CampfireBridge继续作为独立授权商家商品导出来源；后台商品金额不自动转换消费者端展示价。

ObservationEnvelope包含source_kind、source_record_id、session_id、channel、site_confirmation_id、shop_identity、product_identity、variant_selection、price_candidates、observed_at、evidence_id、adapter_version。source_record_id与平台商品ID分开。

## 6. 统一业务模型和写入规则

以下是内部目标字段，不是已经发现的美团协议字段：

- Shop：平台、频道、真实可见平台门店ID（可空）、完整名称、门店地址、身份置信度。
- Product：所属店、真实可见商品ID（可空）、名称、分类、品牌判断和啤酒识别依据。
- SellableVariant：真实可见SKU ID（可空）、已确认销售维度、实际选中状态、库存/可选状态。
- PriceObservation：门店/商品/规格、地点、频道、时间、展示价、划线价、条件价、币种、价格条件、证据。
- CoverageGap：未确认地点、身份不足、缺分类、缺分页、缺规格、缺价、受阻等具体原因。

金额以Decimal处理，数据库/API保持精确表示。没有普通价时允许只保存带条件金额，不能填0或用条件金额补普通价。

门店身份不能按名称全局合并。商品无稳定ID时，同名不同包装必须保持独立观测或等待身份核实。UI位置只能帮助本次会话定位，不作为永久SKU身份。温度、甜度等非销售SKU属性与SKU本身区分保存。

同店跨点重复发现关联到discovery，不重复算已确认实体门店。跨点价格不能无条件合并。同店同规格同采集会话重复页面可去重；不同采集时间的相同价格保留观测/最近确认时间，不让内容哈希吞掉历史。

## 7. 合格价格门槛

只有同时满足以下条件才从原始观测提升为正式价格：

1. 来源允许、实际频道明确；当前地区原生地址及配送上下文已核实，或使用独立且明确标注范围的授权数据源。
2. 门店、商品和实际规格可对应；同名、截断或多金额归属歧义已解决。
3. 规格已实际选中，金额属于该组合；只有规格列表不够。
4. 价格语义、货币和金额单位明确；促销条件不丢失。
5. 时间、来源版本、证据哈希存在，业务上下文未跨页串店或串点。

一个条件失败进入staging/needs_review，不丢原始观测，不提高正式价格填充率。

## 8. 全省发现和续采

21市州/183区县使用当前版本字典，另行维护区划更新。区内多个真实公共地点对应site；网格只是发现候选和展示空白的工具，不能构造虚假地址。补充乡镇需要有来源的乡镇名录。

任务层次：region_candidates -> confirm_site -> discover_directory -> verify_shop -> enumerate_category -> inspect_product -> select_variant -> qualify_price。目录优先于商品搜索，重点酒类渠道可优先出数；其余已发现门店仍需全菜单检查才能覆盖餐厅啤酒。

每任务保存地址/门店身份、分类、续页状态、已观察商品与规格集合、页面指纹、动作预算和结束证据。检查点失效时从可核实的父页面恢复，不盲目接着旧坐标运行。现有3页上限改为可续采时间片，而非全目录终点。

正常解析任务可离线并行；单设备UI依然持锁串行。新网络来源按获授权范围/限额调度。验证或访问拒绝停止相应设备/来源，不能把同一受限工作自动切到其他设备或来源继续请求。

## 9. 接入当前代码的改动清单

以下模块是建议新增项，尚未实现：

- source_registry.py：来源权限范围、启用状态、协议样本/页面版本、验证结论。
- response_import.py：文件大小限制、脱敏检查、JSON/页面状态离线导入，不接收任意URL自动下载。
- schema_profiles/：按来源和版本配置字段路径、金额语义、分页字段及验证证据；没有真实样本就不填猜测路径。
- observation_contracts.py：统一输入信封及字段级验证。
- menu_enumerator.py：真实门店全分类读取与检查点。
- variant_selector.py：逐步选择与联动回读，扩展现有variant_catalogue的检查计划。
- price_qualification.py：来源/身份/选中规格/价格语义/时间证据的提升门槛。
- collection_scheduler.py：续采队列、租约、设备锁、停止原因、人工恢复。

新增表建议source_profiles、schema_versions、raw_observations、sampling_sites、collection_checkpoints、variant_inspections、qualification_failures。通过新迁移实现，保留现有来源隔离，不原地删除待核实零售记录。

## 10. 实施门槛与交付物

第一步：取得同一家真实门店的一组正常页面样本；若能正常取得授权响应，增加对应脱敏样本。产出字段字典、页面状态图和未知字段清单。

第二步：先离线验证一条“店 -> 商品 -> 实际规格 -> 普通展示价”，与页面逐项核对。任何条件价、金额单位误判或串店都阻止正式入库。

第三步：完整跑一家店，验证同名多规格、售罄、不可选组合、促销、分页、分类切换和重启恢复。界面/结构缺字段时要准确报告partial。

第四步：完成另一频道及另一城市适配，再扩大同区多点和全省任务。实际测量每店时间、失败率、人工介入率与新增门店收益，再给运行周期估算，不预先承诺日采集量。

第五步：输出本地价格快照、来源清单、地区覆盖和明确缺口。只有可核对完整门店底册、全菜单及实际规格结果齐备，且采样时间窗口明确，才能声称该范围全量。旧接口或逆向代码存在不构成全量证据。
