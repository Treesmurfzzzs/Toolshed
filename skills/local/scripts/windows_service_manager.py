#!/usr/bin/env python3
"""windows_service_manager - list, inspect and (for allowlisted services) start,
stop or restart Windows services. See skills/local/windows_service_manager.md.

Reading is open; changing is not: start/stop/restart only work for services
named in local.service_control_allowlist (config/local.yaml, empty by default),
and never with -Force, so a service with running dependents is not stopped.
Most services also need an elevated Toolshed - without it Windows refuses and
the skill says so (ERR_PERMISSION_DENIED)."""
import re
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_lib"))
import toolshed_common as tc
import windows_ps as ps

OPS = ("list", "status", "start", "stop", "restart")
CHANGES = {"start": "Start-Service", "stop": "Stop-Service", "restart": "Restart-Service"}
NAME = re.compile(r"^[^\x00-\x1f*?\[\]]{1,256}$")      # exact names: no control or wildcard characters
PATTERN = re.compile(r"^[^\x00-\x1f]{1,256}$")
SELECT = ("Select-Object @{n='name';e={$_.Name}}, @{n='display_name';e={$_.DisplayName}}, "
          "@{n='state';e={$_.Status.ToString()}}, @{n='start_type';e={$_.StartType.ToString()}}")
MAX_LIST = 1000


def _service_error(error, name):
    if "NoServiceFoundForGivenName" in error["id"]:
        return tc.err(tc.ERR_INVALID_INPUT, f"no service named {name!r}")
    if ps.access_denied(error):
        return tc.err(tc.ERR_PERMISSION_DENIED,
                      f"Windows refused ({error['message'].strip()}) - this usually needs an elevated Toolshed")
    return tc.err(tc.ERR_INVALID_INPUT, error["message"].strip() or error["id"])


def run(req):
    op, name = req.get("operation"), req.get("name")
    if op not in OPS:
        return tc.err(tc.ERR_INVALID_INPUT, f"unknown operation {op!r}; use {', '.join(OPS)}")
    if not ps.available():
        return tc.err(tc.ERR_NOT_IMPLEMENTED, "windows_service_manager only runs on Windows; "
                                              "use remote_service_manager for systemd")

    if op == "list":
        pattern, state = req.get("pattern") or "*", req.get("state")
        if not PATTERN.match(pattern):
            return tc.err(tc.ERR_INVALID_INPUT, "pattern must be 1-256 printable characters")
        if state and state not in ("Running", "Stopped", "Paused", "StartPending", "StopPending"):
            return tc.err(tc.ERR_INVALID_INPUT, "state must be Running, Stopped, Paused, StartPending or StopPending")
        where = f" | Where-Object {{ $_.Status.ToString() -eq {ps.quote(state)} }}" if state else ""
        data, error = ps.run(f"ConvertTo-Json -Compress -InputObject @(Get-Service -Name {ps.quote(pattern)} "
                             f"-ErrorAction SilentlyContinue{where} | Sort-Object Name | "
                             f"Select-Object -First {MAX_LIST} | {SELECT})")
        if error:
            return _service_error(error, pattern)
        return tc.ok(services=data or [])

    if not isinstance(name, str) or not NAME.match(name):
        return tc.err(tc.ERR_INVALID_INPUT, "name (the exact service name, no wildcards) is required")
    if op in CHANGES:
        allowed = tc.load_config_section("local.yaml", "local").get("service_control_allowlist") or []
        if name.lower() not in {str(a).lower() for a in allowed}:
            return tc.err(tc.ERR_PERMISSION_DENIED,
                          f"{name!r} is not in local.service_control_allowlist (config/local.yaml) - "
                          f"only listed services may be started, stopped or restarted")
        change = f"{CHANGES[op]} -Name {ps.quote(name)} -Confirm:$false; "
    else:
        change = ""
    data, error = ps.run(f"{change}ConvertTo-Json -Compress -InputObject @(Get-Service -Name {ps.quote(name)} | {SELECT})")
    if error:
        return _service_error(error, name)
    if not data:
        return tc.err(tc.ERR_INVALID_INPUT, f"no service named {name!r}")
    return tc.ok(service=data[0], action=op)


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))
