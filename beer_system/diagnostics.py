"""Read-only prerequisites; never equate installed adb with a connected emulator."""
import json
import os
import platform
import shutil
import subprocess
import sys
from urllib.request import urlopen


def whpx_capability():
    """Query the usable Windows API; WMI CPU flags may be masked by Hyper-V."""
    if os.name != "nt":
        return {"available": None, "reason": "not_windows"}
    try:
        import ctypes
        api = ctypes.WinDLL("WinHvPlatform.dll")
        flag, written = ctypes.c_uint32(), ctypes.c_uint32()
        result = api.WHvGetCapability(0, ctypes.byref(flag), 4, ctypes.byref(written))
        return {"available": bool(flag.value) if result == 0 else None,
                "hresult": hex(result & 0xffffffff)}
    except (OSError, AttributeError):
        return {"available": None, "reason": "api_unavailable"}


def command(argv, timeout=10):
    executable = shutil.which(argv[0])
    if not executable:
        return {"ok": False, "output": "not_found"}
    args = [executable, *argv[1:]]
    if os.name == "nt" and executable.lower().endswith((".cmd", ".bat")):
        args = ["cmd.exe", "/d", "/c", *args]
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=timeout,
                           encoding="utf-8", errors="replace")
        return {"ok": p.returncode == 0, "output": (p.stdout + p.stderr).strip()}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"ok": False, "output": type(exc).__name__}


def parse_devices(output):
    devices = []
    for line in output.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[1] in {"device", "offline", "unauthorized"}:
            devices.append({"udid": parts[0], "state": parts[1],
                            "emulator": parts[0].startswith("emulator-")})
    return devices


def doctor():
    from .store import now
    from .device_gate import gate_path
    checks = {name: command(args) for name, args in {
        "adb": ["adb", "devices", "-l"], "java": ["java", "-version"],
        "node": ["node", "--version"], "appium": ["appium", "--version"],
        "appium_doctor": ["appium", "driver", "doctor", "uiautomator2"],
        "avds": ["emulator", "-list-avds"],
        "emulator_acceleration": ["emulator", "-accel-check"],
    }.items()}
    devices = parse_devices(checks["adb"]["output"]) if checks["adb"]["ok"] else []
    blockers = [name + "_unavailable" for name in ("adb", "java", "node", "appium", "appium_doctor")
                if not checks[name]["ok"]]
    if not any(d["emulator"] and d["state"] == "device" for d in devices):
        blockers.append("no_online_avd")
    try:
        with urlopen(os.getenv("APPIUM_URL", "http://127.0.0.1:4723").rstrip("/") + "/status",
                     timeout=3) as response:
            status = json.load(response)
        ready = status.get("value", {}).get("ready") is True
    except (OSError, ValueError):
        ready = False
    if not ready:
        blockers.append("appium_server_not_ready")
    transport_ready = not blockers
    for channel in ("flash", "food"):
        if not os.getenv(channel.upper() + "_PACKAGE"):
            blockers.append(channel + "_package_unconfigured")
    selected = os.getenv("ANDROID_UDID")
    access_state = None
    if selected and gate_path(selected).exists():
        access_state = json.loads(gate_path(selected).read_text(encoding="utf-8"))
        if access_state.get("status") == "blocked":
            blockers.append("device_manual_review_required")
    host = command(["powershell", "-NoProfile", "-Command",
                    "Get-CimInstance Win32_Processor | Select-Object VirtualizationFirmwareEnabled,SecondLevelAddressTranslationExtensions | ConvertTo-Json"]) if os.name == "nt" else None
    return {"time": now(), "virtualization": {"wmi_cpu": host, "whpx": whpx_capability(),
            "note": "Do not infer BIOS disabled solely from WMI CPU false flags."},
            "python": sys.version.split()[0], "os": platform.platform(),
            "checks": checks, "devices": devices, "appium_server_ready": ready,
            "transport_ready": transport_ready, "platform_access": access_state,
            "environment": {k: os.getenv(k) for k in ("ANDROID_HOME", "JAVA_HOME")},
            "blockers": blockers, "connection_ready": not blockers,
            "live_verified": False}

