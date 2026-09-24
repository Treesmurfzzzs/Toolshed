#!/usr/bin/env python3
"""remote_shell - SSH exec on a configured machine. See skills/remote/remote_shell.md.
Interactive sessions are not supported by this one-shot CLI wrapper - route
those through session_dispatch to open a real terminal instead."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_lib"))
import toolshed_common as tc


def run(req):
    machine_name = req.get("machine")
    command = req.get("command")
    if not machine_name:
        return tc.err(tc.ERR_INVALID_INPUT, "machine is required")
    if req.get("interactive"):
        return tc.err(tc.ERR_NOT_IMPLEMENTED,
                       "interactive SSH sessions are not supported here; use session_dispatch to open a terminal")
    if not command:
        return tc.err(tc.ERR_INVALID_INPUT, "command is required")

    machine, get_err = tc.get_entry("machines.yaml", "machines", machine_name)
    if get_err:
        return tc.err(tc.ERR_INVALID_INPUT, get_err)
    if not tc.which("ssh"):
        return tc.err(tc.ERR_NOT_IMPLEMENTED, "ssh client not found on this machine")

    host, user = machine.get("host"), machine.get("user")
    target = f"{user}@{host}" if user else host
    timeout_sec = req.get("timeout_sec", 30)

    args = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", target, command]
    stdout, stderr, code = tc.run_cmd(args, timeout=timeout_sec)
    if code == -1:
        return tc.err(tc.ERR_TIMEOUT, f"ssh command exceeded {timeout_sec}s")
    return tc.ok(stdout=stdout, stderr=stderr, exit_code=code, session_id=None)


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))
