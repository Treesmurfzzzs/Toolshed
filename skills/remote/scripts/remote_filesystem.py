#!/usr/bin/env python3
"""remote_filesystem - remote file read/write/list/delete/stat via scp+ssh."""
import shlex, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_lib"))
import toolshed_common as tc


def _target(machine):
    host, user = machine.get("host"), machine.get("user")
    return f"{user}@{host}" if user else host


def run(req):
    machine_name, operation, path = req.get("machine"), req.get("operation"), req.get("path")
    if operation not in ("read", "write", "list", "delete", "stat"):
        return tc.err(tc.ERR_INVALID_INPUT, f"unknown operation: {operation!r}")
    if not machine_name or not path:
        return tc.err(tc.ERR_INVALID_INPUT, "machine and path are required")
    machine, get_err = tc.get_entry("machines.yaml", "machines", machine_name)
    if get_err:
        return tc.err(tc.ERR_INVALID_INPUT, get_err)
    if not tc.which("ssh") or not tc.which("scp"):
        return tc.err(tc.ERR_NOT_IMPLEMENTED, "ssh/scp client not found on this machine")
    target = _target(machine)
    remote_path = shlex.quote(path)

    if operation == "read":
        tmp_path = Path(tempfile.mkdtemp()) / "remote_read"
        try:
            _, err_out, code = tc.run_cmd(["scp", "-q", f"{target}:{path}", str(tmp_path)], timeout=30)
            if code != 0:
                return tc.err(tc.ERR_INVALID_INPUT, err_out or "scp read failed")
            content = tmp_path.read_text(errors="replace")
        finally:
            tmp_path.unlink(missing_ok=True)
            tmp_path.parent.rmdir()
        return tc.ok(data=content, bytes_affected=len(content.encode()))

    if operation == "write":
        content = req.get("content")
        if content is None:
            return tc.err(tc.ERR_INVALID_INPUT, "content is required for write")
        with tempfile.NamedTemporaryFile(mode="w", delete=False) as tmp:
            tmp.write(content)
            tmp_path = tmp.name
        _, err_out, code = tc.run_cmd(["scp", "-q", tmp_path, f"{target}:{path}"], timeout=30)
        Path(tmp_path).unlink(missing_ok=True)
        if code != 0:
            return tc.err(tc.ERR_INVALID_INPUT, err_out or "scp write failed")
        return tc.ok(data=None, bytes_affected=len(content.encode()))

    if operation == "list":
        out, err_out, code = tc.run_cmd(["ssh", target, f"ls -la {remote_path}"], timeout=30)
        if code != 0:
            return tc.err(tc.ERR_INVALID_INPUT, err_out or "remote ls failed")
        return tc.ok(data=out.splitlines(), bytes_affected=0)

    if operation == "stat":
        out, err_out, code = tc.run_cmd(["ssh", target, f"stat {remote_path}"], timeout=30)
        if code != 0:
            return tc.err(tc.ERR_INVALID_INPUT, err_out or "remote stat failed")
        return tc.ok(data=out, bytes_affected=0)

    if operation == "delete":
        recursive = bool(req.get("recursive", False))
        rm_flags = "-rf" if recursive else "-f"
        out, err_out, code = tc.run_cmd(["ssh", target, f"rm {rm_flags} {remote_path}"], timeout=30)
        if code != 0:
            return tc.err(tc.ERR_INVALID_INPUT, err_out or "remote delete failed")
        return tc.ok(data=None, bytes_affected=0)


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))
