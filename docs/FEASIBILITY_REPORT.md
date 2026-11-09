# 真实 UI 可行性报告

## 0.4.0 增量验证

以下原报告保留历史状态；当前以[运行与验收](RUNTIME_ACCEPTANCE.md)为准。模拟器/Appium在线、food已有4个原生配送确认点，有界菜单与真实规格摘要回读已运行。14条真实本地商家记录、4家部分菜单、1条本轮food条件啤酒报价；正式普通啤酒价仍0，完整菜单及flash地址未通过。不得沿用历史“未安装”状态，也不得据部分成功宣称全省通过。

## 2026-11-06 当前验收状态

| 能力 | 实际结果 |
|---|---|
| SDK/JDK/ADB/Appium/AVD、美团安装登录 | 已实际运行；无需实体手机 |
| 原生外卖地址适配 | 成都3个公共点确认：群光广场（锦江区）、藏艺商场（武侯区）、西单商场(金沙店)（青羊区） |
| 自动登记目录快照 | 9条真实商家记录；平台ID为空、low身份置信度，包含截断名称 |
| 有界商家翻页 | 已执行2页试跑，仅证明当前容器末端；后续地址栏折叠导致新任务needs_review，未放宽地址检查 |
| 啤酒商品与规格可读性 | 真实零售店5条啤酒卡片，4条有条件展示金额、1条缺价；3份规格弹窗，500ml*1及常温/冰镇可见 |
| 可用于正式统计的啤酒价格 | 0；上述零售页面的频道/地址未确认，选中SKU状态未在XML暴露，单列待核实 |
| 闪购原生地址 | 未确认；未知地址/云端错误，用户确认入口无法打开，不自动重试 |
| 全部分类/规格、成都3地址×双渠道、全省 | NOT VERIFIED |

身份核实由用户手动完成后，使用新证据恢复导航；本轮未再次出现安全验证。旧H403、旧环境缺失和旧零数据描述如下作为历史保留，不代表当前状态。SQLAlchemy/Alembic/PostgreSQL、生产租约队列和完整SKU自动遍历仍待后续阶段。

**用户登录后的最新进展（2026-11-06）**：food渠道的成都群光广场原生地址选择、频道回读、可配送商家列表和单店可见菜单已实际通过。已保存4条商家记录、4条非啤酒饮品菜单观测；完整分类/规格和啤酒价格仍未验证。flash地址尚未重新验证。补充搜索时出现新的身份核实，自动操作已停止并等待用户手动处理。详见 PROGRESS.md 最后一节；以下旧“门店数据为0”等描述保留为历史记录。

**2026-11-06 最新结论**：SDK/JDK/Appium 与32位兼容 AVD 已安装并运行；WHPX 实测可用，旧“虚拟化未启用”的判断已纠正。美团已安装，原生公共地点选择和主首页回读已通过；闪购渠道显示未知地址与 H403，设备自动化已停止。详见 [最新环境报告](ENVIRONMENT_20261106.md) 与 [原生地址遍历设计](NATIVE_ADDRESS_TRAVERSAL.md)。下文保留2026-11-05的历史核查，不代表当前安装状态。

核查日期：2026-11-05（Asia/Shanghai）。结论：**NOT VERIFIED / 环境阻塞**。

## 实测环境

- Windows 11 专业版，10.0.22631；CPU i7-13700KF。
- CIM 报告 VirtualizationFirmwareEnabled=false、SecondLevelAddressTranslationExtensions=false。该结果不能单独证明 CPU 不支持虚拟化；需要在 BIOS/UEFI 与 Windows 虚拟化配置中人工核查。
- PATH Python 为 Anaconda Python 3.7.0；本次使用现有本地 Python 3.12.14，在短路径工程内创建 .venv。
- Node v24.22.1 可用；Appium Python Client 6.1.4 已安装到工程虚拟环境。
- ADB、Java、emulator、Appium server 命令未找到；ANDROID_HOME/JAVA_HOME 未配置。
- 常见 SDK/AVD 安装位置未发现安装；未发现正在运行的模拟器进程；在线设备列表为空。
- Appium 4723 状态服务不可用；flash/food 的真实包名未配置。
- 原始检查保存在本机 data/doctor.json；未采集真实 XML 或截图。

## 可行性闸门

| 闸门 | 状态 | 证据/缺口 |
|---|---|---|
| G0 离线 Python/API | PASS | setup、pytest、HTTP 健康检查实际运行 |
| G0 AVD/Appium | BLOCKED | 缺少 SDK/JDK/Appium，虚拟化待核查，无在线 AVD |
| G1 安装、登录美团 | NOT VERIFIED | 没有可用 AVD，不推断成功 |
| G1 正常切换收货地址 | NOT VERIFIED | 尚无确认的真实采样位置 |
| G2 XML/截图/商品标价文本 | NOT VERIFIED | 无真实页面证据 |
| G3 全分类、滚动末页、SKU | NOT VERIFIED | 仅合成页面验证算法；真实多规格展开尚未实现 |
| 成都 3 地址 × flash/food | NOT VERIFIED | 六个组合均无真实页面证据 |

没有报告真实店铺数、价格、错误率或每店耗时；无全省覆盖声明。

## 已核对的驱动兼容依据

2026-11-05 读取 [UiAutomator2 官方兼容表](https://appium.github.io/appium-uiautomator2-driver/latest/getting-started/)：驱动 5.0.0–8.7.3 对应 Appium 3，9.0.0 起要求 Appium 4；驱动 6.0.0 起最低 Android 8。候选安装使用 Appium 3.8.0 与驱动 8.7.3，**本机尚未安装验证**。

## 恢复真实验证的最小人工操作

1. 在 BIOS/UEFI 检查并启用 CPU 虚拟化，核查 Windows 的虚拟化支持；如需重启由用户完成。
2. 安装 Android Studio、SDK Platform Tools/Emulator、JDK 和含 npm 的 Node；配置 ANDROID_HOME/JAVA_HOME/PATH；建立并启动一个 AVD。
3. 正常安装目标 App，人工登录并进入闪购/外卖；遇验证或账号限制停止，不绕过。用 adb devices -l 确认实例，用 adb shell pm list packages 与前台窗口信息确认真实包名/Activity，分别设置 FLASH_PACKAGE/FOOD_PACKAGE，必要时设置 FLASH_ACTIVITY/FOOD_ACTIVITY。
4. 按 WINDOWS_SETUP.md 安装匹配的 Appium/驱动并运行 Doctor。使用 App 原生收货地址界面确认一个采样点，进入店铺列表、菜单和规格弹窗分别运行 probe。
5. XML/PNG/JSON 仅留本地 data/captures。先检查隐私，再从真实页面建立选择器配置；候选检查工具不等于字段语义验证。
6. 逐页对照商品名称、展示价、划线价、销量作用域，完善原生地址选择、进出店铺、分类滚动和规格展开后，完成成都三地址双渠道试点。现有 run_live.ps1 会继续拒绝启动全自动任务。

安全阻断页面一旦出现，记 blocked、停止自动重试，等待人工处理。

