# Windows 继续运行

在 PowerShell 进入 H:/codex/meituan/sichuan-meituan-beer。Python 必须 >=3.11，推荐 3.12；默认 PATH 的 Python 3.7 不适用。选择实际 Python 3.12 路径：

~~~powershell
pwsh -NoProfile -ExecutionPolicy Bypass -File scripts/setup_windows.ps1 -PythonExecutable '你的Python3.12完整路径'
$env:BEER_PORT='8017'
pwsh -NoProfile -ExecutionPolicy Bypass -File scripts/run_demo.ps1
~~~

离线 WebUI：http://127.0.0.1:8017 。执行策略参数只对该 PowerShell 进程生效，不修改系统策略。setup 检查失败立即退出；若旧 .venv 已由 Python 3.7 创建，先将该目录改名留存，再用 3.12 重建。

~~~powershell
.venv/Scripts/python.exe -m beer_system.cli doctor --output data/doctor.json
.venv/Scripts/python.exe -m beer_system.cli collect-demo --channel flash
.venv/Scripts/python.exe -m beer_system.cli collect-demo --channel food
.venv/Scripts/python.exe -m pytest -q
~~~

collect-demo 只做离线合成流程，不连接美团、不写入真实价格库。

## 模拟器与真实页面

先阅读 FEASIBILITY_REPORT.md。SDK/JDK/AVD 安装和 BIOS 设置尚缺；这部分不能用 Python 依赖替代。准备含 npm 的 Node 安装后，候选组合：

~~~powershell
npm install --global appium@3.8.0
appium driver install uiautomator2@8.7.3
appium driver doctor uiautomator2
adb devices -l
appium --address 127.0.0.1 --port 4723
~~~

在另一个终端，正常登录并手动导航到对应渠道的目标页面后：

~~~powershell
.venv/Scripts/python.exe -m pip install 'Appium-Python-Client>=4,<7'
$env:ANDROID_UDID='adb实际显示的在线AVD标识'
$env:FLASH_PACKAGE='从设备确认的真实包名'
$env:FOOD_PACKAGE='从设备确认的真实包名'
# 如果正常启动需要指定 Activity，分别设置 FLASH_ACTIVITY/FOOD_ACTIVITY
.venv/Scripts/python.exe -m beer_system.cli probe --channel flash
.venv/Scripts/python.exe -m beer_system.cli probe --channel food
.venv/Scripts/python.exe -m beer_system.cli selector-inspect --file 'data/captures/实际证据ID.xml'
~~~

不得将命令中的示意文字当作真实包名。XML、截图、JSON 和候选结果都只在本地 data 下，先核查隐私再分享；不要纳入仓库。一个 AVD 同时只允许一个交互进程。

候选定位符只证明元素出现，不证明它是商品标价。每个字段必须结合截图人工确认；目前未知 selector 均为空。真实全自动入口依然拒绝启动，需完成导航、规格、证据入库和三地址双渠道验证后再解除。

