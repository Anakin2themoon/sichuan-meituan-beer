# 仓库内容与本地恢复

本仓库保存源代码、测试、配置模板、数据库结构、采集策略文档及当次汇总的CSV结果。CSV按本机result/下的相对路径提交，`result/CSV_MANIFEST.json`记录相对路径、行数、字节数、表头和SHA-256，方便核对下载完整性；用于生成合并历史CSV的`result/all-history-20261109/build_consolidated.mjs`也随目录提交。node_modules和本地检查点JSON不提交。当前工程支持带证据的分批采集，不代表已经取得全四川完整数据。执行前阅读CODEX_MASTER_PROMPT.md、DIRECT_BUY_DEFAULT_STRATEGY.md和REGION_DETAIL_RUN.md。

本机data/、虚拟环境、实际门店工作簿、登录状态和设备取证不进入Git。`result/`中CSV会提交；JSON、截图、XML、日志和数据库等易含设备/个人上下文的运行证据仍留在本机。全新克隆后需要重新配置本地依赖，并自行放入已获授权使用的各大区门店分表.xlsx；没有工作簿时部分本地数据测试会跳过。CSV作为观测数据，可能含商家名称、商品和价格信息，应保持仓库私有并按项目数据规则管理。

基础安装与离线测试：

```powershell
python -m venv .venv
./.venv/Scripts/python -m pip install -r requirements-dev.txt
./.venv/Scripts/python -m pytest -q
```

模拟器工具链按现有bootstrap脚本和环境手册配置，工具链位于项目同级toolchain目录，不随Git上传。新机器需重新核实设备序列号、App版本和页面适配，不能复制旧设备恢复证明。历史文档中的H:/路径、结果数量、证据ID和PID是运行记录，不代表新机器当前状态。

运行必须由用户明确要求。默认规格数量1，只查看立即购买后的预览，保留两次独立核验和安全返回要求。暂停状态及H403/身份核实按现行手册处理；Git同步不会恢复采集。
