#!/usr/bin/env python3
"""system_profile - snapshot CPU/mem/disk/net/uptime for the local machine."""
import os, platform, shutil, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_lib"))
import toolshed_common as tc

ALL_FIELDS = ("cpu", "mem", "disk", "net", "uptime")


def _cpu():
    try:
        import psutil  # type: ignore
        return {"percent": psutil.cpu_percent(interval=0.2), "count": psutil.cpu_count()}
    except ImportError:
        load = None
        loadavg_path = Path("/proc/loadavg")
        if loadavg_path.exists():
            load = float(loadavg_path.read_text().split()[0])
        return {"percent": None, "count": os.cpu_count(), "load_1min": load}


def _mem():
    try:
        import psutil  # type: ignore
        vm = psutil.virtual_memory()
        return {"total_mb": vm.total // (1024 ** 2), "used_mb": vm.used // (1024 ** 2), "percent": vm.percent}
    except ImportError:
        meminfo_path = Path("/proc/meminfo")
        if not meminfo_path.exists():
            return {"total_mb": None, "used_mb": None, "percent": None}
        vals = {}
        for line in meminfo_path.read_text().splitlines():
            k, _, v = line.partition(":")
            vals[k.strip()] = int(v.strip().split()[0])
        total, avail = vals.get("MemTotal", 0), vals.get("MemAvailable", 0)
        used = total - avail
        return {"total_mb": total // 1024, "used_mb": used // 1024,
                "percent": round(used / total * 100, 1) if total else None}


def _disk():
    usage = shutil.disk_usage(str(Path.home()))
    return {"total_gb": round(usage.total / 1e9, 1), "used_gb": round(usage.used / 1e9, 1),
            "percent": round(usage.used / usage.total * 100, 1)}


def _net():
    try:
        import psutil  # type: ignore
        io = psutil.net_io_counters()
        return {"bytes_sent": io.bytes_sent, "bytes_recv": io.bytes_recv}
    except ImportError:
        return {"bytes_sent": None, "bytes_recv": None, "note": "install psutil for network counters"}


def _uptime():
    try:
        import psutil  # type: ignore
        return {"seconds": round(time.time() - psutil.boot_time(), 1)}
    except ImportError:
        pass
    if os.name == "nt":
        import ctypes
        tick = ctypes.windll.kernel32.GetTickCount64
        tick.restype = ctypes.c_ulonglong  # default c_int would wrap after ~24 days
        return {"seconds": round(tick() / 1000, 1)}
    uptime_path = Path("/proc/uptime")
    if uptime_path.exists():
        return {"seconds": float(uptime_path.read_text().split()[0])}
    return {"seconds": None, "note": "uptime unavailable on this platform without psutil"}


FIELD_FUNCS = {"cpu": _cpu, "mem": _mem, "disk": _disk, "net": _net, "uptime": _uptime}


def run(req):
    fields = req.get("fields") or list(ALL_FIELDS)
    unknown = set(fields) - set(ALL_FIELDS)
    if unknown:
        return tc.err(tc.ERR_INVALID_INPUT, f"unknown fields: {sorted(unknown)}")
    profile = {"platform": platform.platform(), "hostname": platform.node()}
    for f in fields:
        profile[f] = FIELD_FUNCS[f]()
    return tc.ok(profile=profile)


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))
