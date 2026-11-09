# Campfire 项目结合方案与已实现接入

核查：2026-11-06，仓库 https://github.com/campfire-code/meituan-store-collector ，固定提交 `06c2b595e937ff37d0ac01fc64232869d1917f32`，MIT。源码只读审查副本在本机 `H:/codex/meituan/vendor-review/meituan-store-collector`，不包含在本项目交付包。未执行其Gradle脚本、安装APK或开启额外无障碍权限。

## 能补充什么

上游是安卓商家后台采集器，目标包为 `com.sankuai.meituan.meituanwaimaibusiness`；本机已验证的是消费者App `com.sankuai.meituan`。上游不提供四川门店底册、消费者原生城市切换或任意店铺SKU采集。README明确真实商家版尚未验证。因此不能通过更换包名就声称全省采集完成。

已逐项检查 core/Export.kt、ProductParser.kt、ScrollSession.kt、Model.kt。商品导出列与本机桥接代码保持兼容。其商品名去重不能当平台SKU去重；连续屏相同只能作为停止条件，不能取代本机全部分类/规格的完成证明。商家后台价格、订单收入和消费者展示价不是同一字段。

## 实际接入

`campfire_bridge.py` 接收上游UTF-8 BOM商品CSV，严格核对商品表头，拒绝订单、评价、财务和售后导出。需要显式提供四川区县和带时区的声明采样时间；区县是导入方提供的上下文，不是平台地址验证。导出文件SHA256和行号保留用于回溯，同名行不折叠为SKU。仅保留商品相关字段，不复制完整CSV进入项目。

观测进入新增表 `merchant_export_observations`，qualification固定为merchant_export_unverified，不写shops/products/prices、不增加配送确认和覆盖率。示例/演示门店强制synthetic，默认API不显示。后台金额仅作为待核实金额，原价保留原文，不猜测成消费者划线价；月售原文不变成精确销量。

~~~powershell
. ./scripts/use_toolchain.ps1
.venv/Scripts/python.exe -m beer_system.cli import-campfire-products --file '本机授权商品导出.csv' --district-code 510104 --observed-at '2026-11-06T11:00:00+08:00' --authorized-merchant-export
~~~

只读查询：`GET /api/v1/merchant-export-observations`。没有提供真实授权商品文件，本次没有新增真实商家后台数据；测试文件全部隔离在pytest临时目录。

## 全四川的继续路径

1. 消费者端：继续现有21市州/183区县计划，逐城市取证简称与选择器，两个频道独立确认公共采样点，再发现目录和逐店菜单。
2. 授权商家端：用上游读取账号本身可管理的门店，商品导出经桥接入待核实区，作为补充数据源。
3. 真正的价格入库仍需可核查频道、地址、时间、门店身份和SKU证据；不能把商家可管理门店当四川全体门店。

当前消费者试点：3个food地址、9条商家记录；已访问2家餐厅但全部菜单/规格未完成，正式啤酒价格0。另有5条零售啤酒卡片及3份规格观测待核实。flash地址入口不可用。环境和后续恢复状态以本机探针为准。
