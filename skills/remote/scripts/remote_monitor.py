#!/usr/bin/env python3
"""remote_monitor - tail logs / metrics / watch a process on a remote machine.
One-shot snapshot rather than a live stream (see skill notes)."""
import shlex, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_lib"))
import toolshed_common as tc


def run(req):
    machine_name, mode, target_arg = req.get("machine"), req.get("mode"), req.get("target")
    if mode not in ("tail_log", "metrics", "watch_process"):
        return tc.err(tc.ERR_INVALID_INPUT, f"unknown mode: {mode!r}")
    if not machine_name:
        return tc.err(tc.ERR_INVALID_INPUT, "machine is required")
    machine, get_err = tc.get_entry("machines.yaml", "machines", machine_name)
    if get_err:
        return tc.err(tc.ERR_INVALID_INPUT, get_err)
    auth_err = tc.machine_auth_error(machine)
    if auth_err:
        return tc.err(tc.ERR_NOT_IMPLEMENTED, auth_err)
    if not tc.which("ssh"):
        return tc.err(tc.ERR_NOT_IMPLEMENTED, "ssh client not found on this machine")

    if mode == "tail_log":
        if not target_arg:
            return tc.err(tc.ERR_INVALID_INPUT, "target (log path) is required for tail_log")
        out, err_out, code = tc.run_cmd(tc.ssh_args(machine, f"tail -n 200 {shlex.quote(target_arg)}"), timeout=30)
        if code != 0:
            return tc.err(tc.ERR_INVALID_INPUT, err_out or "tail failed")
        return tc.ok(stream_handle=None, metrics_snapshot=None, lines=out.splitlines())

    if mode == "metrics":
        cmd = "uptime && echo --- && free -m && echo --- && df -h"
        out, err_out, code = tc.run_cmd(tc.ssh_args(machine, cmd), timeout=30)
        if code != 0:
            return tc.err(tc.ERR_INVALID_INPUT, err_out or "metrics collection failed")
        return tc.ok(stream_handle=None, metrics_snapshot=out)

    if mode == "watch_process":
        if not target_arg:
            return tc.err(tc.ERR_INVALID_INPUT, "target (process name) is required for watch_process")
        # pgrep never matches itself; exit 1 just means "no match"
        cmd = f"pgrep -a -i -f -- {shlex.quote(target_arg)} || true"
        out, err_out, code = tc.run_cmd(tc.ssh_args(machine, cmd), timeout=30)
        if code != 0:
            return tc.err(tc.ERR_INVALID_INPUT, err_out or "process lookup failed")
        return tc.ok(stream_handle=None, metrics_snapshot=None, matches=out.splitlines())


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))
