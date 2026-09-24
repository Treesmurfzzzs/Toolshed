#!/usr/bin/env python3
"""remote_service_manager - start/stop/restart/status a systemd service on a
remote Linux machine. Windows Service API target is not implemented.
Authorization (allowed_services) is enforced by permission_guard at the
agent layer, not duplicated here - see agents/remote_agent.md."""
import shlex, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_lib"))
import toolshed_common as tc


def run(req):
    machine_name, service, action = req.get("machine"), req.get("service"), req.get("action")
    if action not in ("start", "stop", "restart", "status"):
        return tc.err(tc.ERR_INVALID_INPUT, f"unknown action: {action!r}")
    if not machine_name or not service:
        return tc.err(tc.ERR_INVALID_INPUT, "machine and service are required")
    machine, get_err = tc.get_entry("machines.yaml", "machines", machine_name)
    if get_err:
        return tc.err(tc.ERR_INVALID_INPUT, get_err)
    if machine.get("os", "linux") != "linux":
        return tc.err(tc.ERR_NOT_IMPLEMENTED, "only systemd (linux) targets are implemented")

    host, user = machine.get("host"), machine.get("user")
    ssh_target = f"{user}@{host}" if user else host
    cmd = f"sudo systemctl {action} {shlex.quote(service)} 2>&1"
    out, err_out, code = tc.run_cmd(["ssh", ssh_target, cmd], timeout=30)

    state = "unknown"
    if "active (running)" in out:
        state = "running"
    elif code == 0 and action == "stop":
        state = "stopped"
    elif "inactive" in out:
        state = "stopped"
    elif code != 0:
        state = "failed"
    return tc.ok(service_state=state, logs_tail=out)


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))
