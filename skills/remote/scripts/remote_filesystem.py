#!/usr/bin/env python3
"""remote_filesystem - remote file read/write/list/delete/stat via scp+ssh.

scp runs with its working directory set to a private temp folder and a bare
local filename: a Windows path like C:\\...\\f would be read by scp as host "C".
Text is transferred as UTF-8."""
import shlex, shutil, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_lib"))
import toolshed_common as tc

LOCAL_NAME = "transfer"


def _fail(message, stderr):
    return tc.err(tc.ERR_INVALID_INPUT, (stderr or "").strip() or message)


def run(req):
    machine_name, operation, path = req.get("machine"), req.get("operation"), req.get("path")
    if operation not in ("read", "write", "list", "delete", "stat"):
        return tc.err(tc.ERR_INVALID_INPUT, f"unknown operation: {operation!r}")
    if not machine_name or not path:
        return tc.err(tc.ERR_INVALID_INPUT, "machine and path are required")
    machine, get_err = tc.get_entry("machines.yaml", "machines", machine_name)
    if get_err:
        return tc.err(tc.ERR_INVALID_INPUT, get_err)
    auth_err = tc.machine_auth_error(machine)
    if auth_err:
        return tc.err(tc.ERR_NOT_IMPLEMENTED, auth_err)
    if not tc.which("ssh") or not tc.which("scp"):
        return tc.err(tc.ERR_NOT_IMPLEMENTED, "ssh/scp client not found on this machine")
    remote_path = shlex.quote(path)

    if operation in ("read", "write"):
        work = Path(tempfile.mkdtemp(prefix="toolshed-scp-"))
        try:
            local = work / LOCAL_NAME
            if operation == "read":
                _, err_out, code = tc.run_cmd(tc.scp_args(machine, ("remote", path), LOCAL_NAME),
                                              timeout=30, cwd=str(work))
                if code != 0:
                    return _fail("scp read failed", err_out)
                content = local.read_bytes().decode("utf-8", errors="replace")
                return tc.ok(data=content, bytes_affected=len(content.encode()))
            content = req.get("content")
            if content is None:
                return tc.err(tc.ERR_INVALID_INPUT, "content is required for write")
            local.write_bytes(content.encode("utf-8"))
            _, err_out, code = tc.run_cmd(tc.scp_args(machine, LOCAL_NAME, ("remote", path)),
                                          timeout=30, cwd=str(work))
            if code != 0:
                return _fail("scp write failed", err_out)
            return tc.ok(data=None, bytes_affected=len(content.encode()))
        finally:
            shutil.rmtree(work, ignore_errors=True)

    commands = {"list": f"ls -la {remote_path}", "stat": f"stat {remote_path}",
                "delete": f"rm {'-rf' if req.get('recursive') else '-f'} {remote_path}"}
    out, err_out, code = tc.run_cmd(tc.ssh_args(machine, commands[operation]), timeout=30)
    if code != 0:
        return _fail(f"remote {operation} failed", err_out)
    data = out.splitlines() if operation == "list" else (out if operation == "stat" else None)
    return tc.ok(data=data, bytes_affected=0)


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))
