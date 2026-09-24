#!/usr/bin/env python3
"""remote_service_manager - start/stop/restart/status a systemd service on a
remote Linux machine. Windows Service API target is not implemented.
Authorization (allowed_services) is enforced by permission_guard at the
agent layer, not duplicated here - see agents/remote_agent.md."""
import shlex, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_lib"))
import toolshed_common as tc

MARK = "__toolshed_state__"
STATES = {"active": "running", "reloading": "running", "activating": "starting",
          "deactivating": "stopping", "inactive": "stopped", "failed": "failed"}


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

    auth_err = tc.machine_auth_error(machine)
    if auth_err:
        return tc.err(tc.ERR_NOT_IMPLEMENTED, auth_err)
    if not tc.which("ssh"):
        return tc.err(tc.ERR_NOT_IMPLEMENTED, "ssh client not found on this machine")
    # status needs no privileges; changes use `sudo -n`, which fails at once
    # instead of waiting for a password nobody can type (grant NOPASSWD per service)
    prefix = "systemctl --no-pager" if action == "status" else "sudo -n systemctl"
    unit = shlex.quote(service)
    cmd = f"{prefix} {action} {unit} 2>&1; echo {MARK} $? $(systemctl is-active {unit})"
    out, err_out, code = tc.run_cmd(tc.ssh_args(machine, cmd), timeout=30)
    if code == 255:
        return tc.err(tc.ERR_INVALID_INPUT, f"ssh to {machine_name!r} failed: {err_out.strip()}")
    logs, _, tail = out.rpartition(MARK)
    fields = tail.split()
    if len(fields) < 2:
        return tc.err(tc.ERR_INVALID_INPUT, (out + err_out).strip() or "no reply from systemctl")
    exit_code, active = int(fields[0]), fields[1]
    if "a password is required" in logs:
        return tc.err(tc.ERR_PERMISSION_DENIED,
                      f"remote user needs passwordless sudo for `systemctl {action} {service}`")
    if action != "status" and exit_code != 0:  # status exits 3 for a stopped unit - not an error
        return tc.err(tc.ERR_INVALID_INPUT, logs.strip() or f"systemctl {action} failed ({exit_code})")
    return tc.ok(service_state=STATES.get(active, "unknown"), logs_tail=logs.strip())


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))
