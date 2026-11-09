# 成都大区批次执行入口

更新：2026-11-09。现行完整规则统一在[默认直购采集手册](DIRECT_BUY_DEFAULT_STRATEGY.md)，执行前必须阅读。旧购物车/全规格流程仅保留在[历史归档](archive/REGION_DETAIL_RUN_20261109_HISTORY.md)，不能作为新批次操作规范。

## 用户确认的交付口径

`成都大区商品观测.csv`没有问题，继续作为12列主交付表，合并完整与待补最新观测，允许真实NULL。不要改成只含成功商品，也不要删除待补。`成都大区啤酒完整报价.csv`用于完整价格分析，`默认规格待复核.csv`用于补查，二者配套保留。

## 本批范围

- 来源：各大区门店分表.xlsx；成都大区780行、21市州，成都市601行只是其中一部分。
- 来源SHA：4941aca5bf80c8eba997ac859ae6d88189880d0138c698b67455ca4f69117bb9。
- 输出：result/chengdu-region-details-20261108-163828；索引data/current_detail_region.json。
- 只采每商品默认规格、数量1；立即购买进入预览，六金额对账，两次独立核验后归入完整报价。不加购、不提交、不支付。

## 恢复命令

仅在用户要求执行、确认实际进程不存活、设备门禁满足恢复条件且未完成事务已核对后运行：

```powershell
Set-Location H:/codex/meituan/sichuan-meituan-beer
. ./scripts/use_toolchain.ps1
./.venv/Scripts/python scripts/collect_region_details.py --region 成都大区 --output result/chengdu-region-details-20261108-163828 --resume --strategy direct-buy-default --execute
```

不传--execute不操作设备，但仍会保存批次和更新索引。创建新批次换新output、去掉--resume；恢复时来源SHA及大区必须相同。命令不会自动解除身份核实/H403门禁。

## 验收和读取顺序

1. 先看真实进程/运行句柄、设备门禁、run.json、ui_intent.json，不只看旧PID或索引。
2. 看run.json.export_files获取当前CSV实际路径；文件占用时可能指向内容哈希snapshot。
3. 看主观测表、完整报价表、待复核表和门店覆盖进度，完整/待补分别统计。
4. 查direct_buy_default/products下的两次检查、默认规格、金额与返回证据，必要时核对data/captures原始XML/PNG。
5. 全量必须有全部门店及菜单末尾证据；测试通过或几条真实报价不能证明780家完成。

当前整理时检查点为7件完整、1件待补、主观测8行、完整门店0，批次已因最新身份核实停止。这是检查点记录，不替代实时状态。最新几何末尾规则尚未完成跨店/跨市全轮实测；本次整理文档不重启采集。
# 2026-11-09 启动与执行前检查增量

启动/优化配置及精确范围见`DIRECT_BUY_DEFAULT_STRATEGY.md`第19节。当前保持用户暂停；本次执行已启动`SichuanMeituan30`，profile为`gpu-auto-trial`，并校准时区Asia/Shanghai。正常启动不是登录/业务恢复证明，不自动执行下面的历史恢复命令。后续同AVD已在运行时，启动脚本只报告复用且参数未应用；切换渲染profile须先按第19节确认状态后关闭并重启。

明细worker及样本--execute入口已接入暂停检查，`collection_pause.json`必须在后续明确恢复授权及现场核实后设active；访问门禁仍单独核验。菜单导航部分改用save_checkpoint，若run.json.views_dirty=true，CSV可能落后于最近导航；商品完成和worker退出仍完整save，不降低商品核验要求。

