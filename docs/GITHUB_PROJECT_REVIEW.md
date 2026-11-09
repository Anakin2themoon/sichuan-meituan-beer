# GitHub源码下载、适配审查与集成结果

核查日期：2026-11-06。通过GitHub连接器搜索消费者外卖、Appium、闪购、菜单、商品价格和UiAutomator2相关仓库；排除无关搜索结果和同源重复fork。本机共保存10个相关源码checkout，目录为 `H:/codex/meituan/vendor-review`。精确40位提交、提交日期、许可证文件和采用决定记录在 `config/github_integrations.json`；可执行 `python scripts/audit_github_checkouts.py` 重新核对本机checkout。

结论：**以下已审查项目中，没有一个已证明能直接导出四川所有美团商家的全部啤酒SKU当前展示价。** 已实际接入两项能力；其余源码保留供审查，未把不能运行或不适用的项目包装成采集能力。

## 源码逐项对照

| 仓库 | 核查源码/功能 | 采用决定与具体缺口 |
|---|---|---|
| [campfire-code/meituan-store-collector](https://github.com/campfire-code/meituan-store-collector) | core/Export.kt、ProductParser.kt、ScrollSession.kt；MIT | 已接授权商品CSV桥接。面向商家后台、不是任意消费者门店；上游真实商家版未验证。商品名不能替代SKU ID。 |
| [openatx/uiautomator2](https://github.com/openatx/uiautomator2) | README、LICENSE、uiautomator2/__init__.py；MIT | 已接3.7.1只读取证后端，真实AVD通过。它是自动化基础库，不自带四川地址/目录/菜单业务。 |
| [Miscf/Meituan-Spider](https://github.com/Miscf/Meituan-Spider) | program/Store/SelectArea.py、DownloadStoreMessage.py | 2020旧消费者Appium脚本，可参考区域/目录流程。旧Activity、旧元素API、固定坐标与循环不能直接沿用；门店人均信息不是啤酒商品价；无独立LICENSE文件。未复制源码或旧定位符。 |
| [oscarka/meituan-cli](https://github.com/oscarka/meituan-cli) | device.py、meituan.py的get_menu与餐厅列表解析、README | 接近消费者端，但包含加购、结算和验证码脚本；未整包执行。菜单浮点数/坐标邻近拼接无法保证SKU与价格归属，也没有全省地址/覆盖证明。README称MIT，未发现独立LICENSE文件。 |
| [felix6328/competitor-app-inspector-mvp](https://github.com/felix6328/competitor-app-inspector-mvp) | README、runner/report/preflight结构 | 页面体验和营销巡检，不是所有商家/完整SKU遍历。保留证据/停止策略参考，无独立LICENSE文件，未复制执行。 |
| [ziyuxxs/retail-omnichannel-analysis](https://github.com/ziyuxxs/retail-omnichannel-analysis) | README、分析Skill结构 | 是已有数据分析工作流，明确要求自备采集工具；不能提供新增四川门店或价格。无独立LICENSE文件，未自动安装Skill。 |
| [2JumpSinA/waimai-ops-kit](https://github.com/2JumpSinA/waimai-ops-kit) | README及dashboard/broadcast模块职责 | 美团医药/淘宝闪购商家经营看板，与消费者美团啤酒目录不同。不启用经营账号接口、企微推送或计划任务。 |
| [mudiyouyou/waimai-crawler](https://github.com/mudiyouyou/waimai-crawler) | README的后台订单/导出配置 | 2017商家订单流程且依赖验证码识别；订单收入不是商品标价，不接入。 |
| [qingfusheng/meituanwaimai_Crawler](https://github.com/qingfusheng/meituanwaimai_Crawler) | README、selenium/pyppeteer入口结构 | 描述包含验证破解，不执行、不集成该功能，也不将其当可运行数据源。 |
| [FayeWangCC/MeiTuanSpider](https://github.com/FayeWangCC/MeiTuanSpider) | MT_SUM/CPC/DISCOUNT模块职责 | 商家运营、广告和折扣数据脚本；无任意消费者门店发现和完整SKU证据，无独立LICENSE文件，不接取数接口。 |

“无独立LICENSE文件”不等于已确认禁止一切使用；当前做法是保留本机审查副本，不复制进交付源码或执行它们。独立MIT许可已保存在docs/third_party。下载checkout与实际安装的PyPI发行版是两个独立版本维度，登记表明确区分，不假定两者字节相同。

## 真正落入本机项目的代码

1. `campfire_bridge.py` + 增量表007：商品CSV格式核验、授权/区县/时间约束、文件哈希/源行号、示例隔离、独立后台观测；API `/api/v1/merchant-export-observations`。
2. `u2_probe.py`：可显式选择的只读XML/PNG后端，共用device_lock、device_gate、安全阻断和本地证据结构。没有点击、加购、结算、验证码操作、私有签名或自动频道跳转。当前页必须已是配置的真实App；不会猜测包名或自动打开其他App。
3. `/api/v1/system/integrations`、控制台“开源集成”页：展示实际下载/采用状态和缺口。配置登记不是采集结果，不影响价格/覆盖统计。

~~~powershell
. ./scripts/use_toolchain.ps1
.venv/Scripts/python.exe -m pip install -r requirements-u2.txt
# 正常打开目标App后选择后端；它读取当前页，不主动选地址或进入商家：
.venv/Scripts/python.exe -m beer_system.cli probe --channel food --backend uiautomator2
# 默认仍为Appium：
.venv/Scripts/python.exe -m beer_system.cli probe --channel food
~~~

单设备同一时间只能有一个后端。当前Appium3的会话清单接口返回404时，U2适配器会拒绝连接，要求先停止本项目Appium服务以排除并发；不能把404当没有会话。本次在单设备锁内完成U2真实取证，再恢复Appium并复测其探针。出现平台验证时两个后端都停止，不自动切换后端继续访问。

真实U2证据：`db2e018b866445e0a688082bfe8b5ff4`，XML/PNG哈希保存在本机metadata，无验证提示，37个文本节点；频道语义仍未确认，新增正式价格为0。原始证据不进入ZIP。

## 达到全四川目标还缺什么

现有系统负责21市州/183区县计划、真实原生公共地址、双频道隔离、商家目录、逐店分类/规格、价格快照和来源。已确认的3个food点不能推导flash配送，9条低置信度商家记录不能作为平台全量底册。完整菜单0、正式啤酒价0；另有5条零售啤酒卡片和3份规格快照待核实。flash地址入口此前不可用，不能用这些GitHub工具规避该限制。

下一阶段应先完成可稳定回读的目录/逐店SKU与成都3地址双频道，再按城市扩展取证和运行；中断保存断点，未知简称/布局交人工复核。没有完整平台门店底册时，全省门店覆盖率保持未知。新增授权商家文件只能补充相应门店，不能补足整个四川。
