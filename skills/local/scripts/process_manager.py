#!/usr/bin/env python3
"""process_manager - start/stop/signal/monitor local processes.

Windows: liveness is read with OpenProcess/GetExitCodeProcess - never
os.kill(pid, 0), which on Windows sends CTRL_C_EVENT to a process group -
and stop/SIGTERM/SIGKILL use `taskkill /T /F` so the command started under
cmd.exe dies with its shell instead of being orphaned."""
import json, os, signal as signal_mod, subprocess, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_lib"))
import toolshed_common as tc

STATE_FILE = tc.toolshed_root() / "logs" / "processes.json"
WINDOWS = os.name == "nt"
NO_WINDOW = 0x08000000  # CREATE_NO_WINDOW
WIN_STOP_SIGNALS = ("SIGTERM", "SIGKILL")


def _load_state():
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {}
    return {}


def _save_state(state):
    tc.atomic_write(STATE_FILE, json.dumps(state))


def _resource_usage(pid):
    try:
        import psutil  # type: ignore
        p = psutil.Process(pid)
        return {"cpu_pct": p.cpu_percent(interval=0.1), "mem_mb": round(p.memory_info().rss / 2 ** 20, 1)}
    except Exception:  # psutil missing, or the process is gone / not ours
        pass
    mem_mb = None
    status_path = Path(f"/proc/{pid}/status")
    if status_path.exists():
        for line in status_path.read_text(encoding="utf-8").splitlines():
            if line.startswith("VmRSS:"):
                mem_mb = round(int(line.split()[1]) / 1024, 1)
    return {"cpu_pct": None, "mem_mb": mem_mb}


def _win_pid_alive(pid):
    import ctypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return ctypes.get_last_error() == 5  # access denied: exists but isn't ours
    try:
        code = ctypes.c_ulong()
        return bool(kernel32.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259  # STILL_ACTIVE
    finally:
        kernel32.CloseHandle(handle)


def _win_kill_tree(pid):
    proc = subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, text=True,
                          errors="replace", creationflags=NO_WINDOW)
    if proc.returncode == 0:
        return None
    detail = (proc.stderr or proc.stdout).strip()
    code = tc.ERR_PERMISSION_DENIED if "denied" in detail.lower() else tc.ERR_INVALID_INPUT
    return tc.err(code, detail or f"taskkill failed for pid {pid}")


def _pid_alive(pid):
    """True if the pid exists and is not a zombie. A zombie still holds a
    PID (os.kill(pid, 0) succeeds) even though it has finished running and
    is just waiting to be reaped - in a container without a reaping init,
    that wait never happens, so we check /proc state on Linux to avoid
    reporting a finished process as still "running" forever."""
    if WINDOWS:
        return _win_pid_alive(pid)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    status_path = Path(f"/proc/{pid}/status")
    if status_path.exists():
        for line in status_path.read_text(encoding="utf-8").splitlines():
            if line.startswith("State:") and "Z (zombie)" in line:
                return False
    return True


def run(req):
    op = req.get("operation")
    if op not in ("start", "stop", "signal", "status", "list"):
        return tc.err(tc.ERR_INVALID_INPUT, f"unknown operation: {op!r}")
    if op in ("start", "stop", "signal"):
        try:
            with tc.file_lock(STATE_FILE):
                return _run_locked(op, req)
        except tc.LockTimeout as e:
            return tc.err(tc.ERR_TIMEOUT, str(e))
    return _run_locked(op, req)


def _run_locked(op, req):
    state = _load_state()

    if op == "list":
        return tc.ok(processes=[{"pid": int(pid), **info} for pid, info in state.items()])

    if op == "start":
        target = req.get("target")
        if not target:
            return tc.err(tc.ERR_INVALID_INPUT, "target (command) is required for start")
        detach = ({"creationflags": 0x00000200 | NO_WINDOW} if WINDOWS  # CREATE_NEW_PROCESS_GROUP
                  else {"start_new_session": True})
        proc = subprocess.Popen(target, shell=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, **detach)
        state[str(proc.pid)] = {"command": target, "started_at": time.time(), "owner": "toolshed"}
        _save_state(state)
        return tc.ok(pid=proc.pid, state="running", resource_usage=_resource_usage(proc.pid))

    target = req.get("target")
    if not target:
        return tc.err(tc.ERR_INVALID_INPUT, "target (pid) is required")
    pid = int(target)
    owned = str(pid) in state
    if op in ("stop", "signal") and not owned and not req.get("override"):
        return tc.err(tc.ERR_PERMISSION_DENIED,
                       f"pid {pid} was not started by this agent; pass override=true to force")

    if op == "status":
        alive = _pid_alive(pid)
        return tc.ok(pid=pid, state="running" if alive else "not_found",
                      resource_usage=_resource_usage(pid) if alive else {})

    sig_name = req.get("signal", "SIGTERM") if op == "signal" else "SIGTERM"
    if WINDOWS:
        if sig_name not in WIN_STOP_SIGNALS:
            return tc.err(tc.ERR_NOT_IMPLEMENTED, f"{sig_name} has no Windows equivalent; use SIGTERM or SIGKILL")
        if not _pid_alive(pid):
            return tc.err(tc.ERR_INVALID_INPUT, f"no such process: {pid}")
        failure = _win_kill_tree(pid)
        if failure:
            return failure
    else:
        sig = getattr(signal_mod, sig_name, signal_mod.SIGTERM)
        try:
            os.kill(pid, sig)
        except ProcessLookupError:
            return tc.err(tc.ERR_INVALID_INPUT, f"no such process: {pid}")
        except PermissionError as e:
            return tc.err(tc.ERR_PERMISSION_DENIED, str(e))
    if str(pid) in state:
        del state[str(pid)]
        _save_state(state)
    # brief poll so a fast-dying process (e.g. SIGTERM on sleep) reports
    # "stopped" rather than a stale "running" from a same-tick recheck
    still_alive = _pid_alive(pid)
    for _ in range(5):
        if not still_alive:
            break
        time.sleep(0.05)
        still_alive = _pid_alive(pid)
    return tc.ok(pid=pid, state="stopping" if still_alive else "stopped", resource_usage={})


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))
