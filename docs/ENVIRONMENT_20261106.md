# 2026-11-06 环境恢复与真实试点

## 已解决并实测

| 项目 | 结果 |
|---|---|
| JDK | Microsoft OpenJDK 21.0.13.0.2，官方 ZIP + SHA256 校验 |
| Node/npm | Node 22.23.4 / npm 10.9.9，官方 ZIP + SHA256 |
| SDK CLI | 官方仓库命令行工具23，官方仓库校验值核对 |
| ADB / Emulator | platform-tools 37.0.1 / emulator 37.2.13 |
| Android SDK | platforms android-34 / build-tools 34.0.0，Google APIs API34 x86_64、API30 x86 |
| Appium | 3.8.0，UiAutomator2 8.7.3，Doctor 必需项0项待修复 |
| WHPX | WHvGetCapability 返回可用，emulator -accel-check 明确显示 installed and usable |
| AVD | SichuanMeituan30 已启动，emulator-5554 在线，sys.boot_completed=1 |
| Appium 会话 | Android14桌面、Android11美团均真实取得XML与PNG |
| 美团 APK | 官网下载页提供12.68.402，apksigner验证通过，实际安装成功 |

**纠正旧结论**：WMI CPU 的 VirtualizationFirmwareEnabled=false 不能单独证明 BIOS 虚拟化未启用。本机 HypervisorPresent=true，WHPX API 与 Emulator 自检均成功。本次未修改 BIOS、未安装系统驱动、未要求重启。

工具安装在 H:/codex/meituan/toolchain，环境只在项目 PowerShell 进程内设置；没有覆盖全局 PATH/JAVA_HOME。下载来源、校验值见本机 toolchain/manifest.json。

Android14 AVD只支持 x86_64/arm64-v8a，而官方 APK 原生库为32位 armeabi，安装明确失败。改用官方 Android11 x86 镜像后，系统支持 x86/armeabi-v7a/armeabi，APK正常安装。没有改写 APK、设备身份或平台校验。

## 真实应用现状

- 设备实际确认包名 com.sankuai.meituan；启动 Activity 从 APK 元信息及实际前台确认，不是猜测。
- 美团主页面可读，首页有闪购/外卖入口。
- 进入闪购遇到“身份核实／滑块验证”，自动操作停止；用户随后明确告知已手工完成。
- 只读确认验证消失后，正常使用原生地址搜索，实际得到成都锦江区5条公共地点候选。
- 实际选择群光广场，主 App 回读“成都 · 群光广场”。
- 再进入闪购，出现“未知地址”、H403及联系客服提示，设备两渠道自动操作已持久标记 blocked，不点击重试。
- 没有真正取得店铺目录或啤酒 SKU；没有把公共地点选择成功冒充可配送成功。

当前剩余阻断是平台页面可用性，已经不是“未安装SDK/JDK/Appium/模拟器”。

## 重用已装环境

~~~powershell
. ./scripts/use_toolchain.ps1
adb devices -l
emulator -accel-check
appium.cmd driver doctor uiautomator2
.venv/Scripts/python.exe -m beer_system.cli doctor --output data/doctor_current.json
~~~

如服务停止，可在独立终端运行：

~~~powershell
. ./scripts/use_toolchain.ps1
appium.cmd --address 127.0.0.1 --port 4723 --log-level warn --log data/appium.log
~~~

如 AVD 停止：

~~~powershell
pwsh -NoProfile -ExecutionPolicy Bypass -File scripts/start_emulator.ps1 -Name SichuanMeituan30 -Visible
~~~

device_blocks 下的受阻记录不会自动删除。平台访问需要人工恢复并有新的正常页面证据后，再明确恢复采集。只读取证可用于确认恢复，不能在 blocked 状态继续点击/输入/重试。

## 官方依据

- [Android 官方 SDK 工具](https://developer.android.com/studio)
- [Android Emulator 加速](https://developer.android.com/studio/run/emulator-acceleration)
- [Microsoft WHvGetCapability](https://learn.microsoft.com/en-us/virtualization/api/hypervisor-platform/funcs/whvgetcapability)
- [Microsoft OpenJDK](https://learn.microsoft.com/en-us/java/openjdk/download)
- [美团官网下载页](https://i.meituan.com/client/homemt)

