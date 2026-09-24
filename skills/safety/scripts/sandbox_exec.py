#!/usr/bin/env python3
"""sandbox_exec - run a command in an isolated container.
Uses Docker (--network=none, memory/cpu limits). Without a reachable Docker it
fails closed with ERR_NOT_IMPLEMENTED: callers pick this skill *because* the
command is untrusted, so running it on the host instead would be the one
thing it must never do. For read-only commands without Docker, use
restricted_exec (allowlisted argv, no shell, paths confined to the sandbox)."""
import subprocess, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_lib"))
import toolshed_common as tc

MAX_SANDBOX_TIMEOUT = 300
DEFAULT_IMAGE = "python:3.12-slim"


def run(req):
    command = req.get("command")
    timeout_sec = req.get("timeout_sec")
    if not command:
        return tc.err(tc.ERR_INVALID_INPUT, "command is required")
    if not timeout_sec:
        return tc.err(tc.ERR_INVALID_INPUT, "timeout_sec is required")
    if timeout_sec > MAX_SANDBOX_TIMEOUT:
        return tc.err(tc.ERR_INVALID_INPUT, f"timeout_sec exceeds safety.max_sandbox_timeout ({MAX_SANDBOX_TIMEOUT})")

    limits = req.get("resource_limits") or {}
    docker_usable = False
    if tc.which("docker"):
        _, _, ping_code = tc.run_cmd(["docker", "info"], timeout=3)
        docker_usable = ping_code == 0
    if not docker_usable:
        tc.audit_log({"actor": "sandbox_exec", "action": "sandbox_exec", "outcome": "refused",
                      "reason": "no isolation available (Docker not reachable)"})
        return tc.err(tc.ERR_NOT_IMPLEMENTED, "no sandbox available: Docker isn't installed or running, and "
                      "sandbox_exec never falls back to the host. For a read-only command use restricted_exec.")
    mode = "docker"
    args = ["docker", "run", "--rm", "--network=none",
            f"--memory={limits.get('mem', '256m')}", f"--cpus={limits.get('cpu', '1')}",
            DEFAULT_IMAGE, "sh", "-c", command]

    try:
        proc = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=timeout_sec)
    except subprocess.TimeoutExpired:
        tc.audit_log({"actor": "sandbox_exec", "action": "sandbox_exec", "outcome": "timeout", "mode": mode})
        return tc.err(tc.ERR_TIMEOUT, f"command exceeded {timeout_sec}s")
    except FileNotFoundError as e:
        return tc.err(tc.ERR_NOT_IMPLEMENTED, str(e))

    audit_path = tc.audit_log({"actor": "sandbox_exec", "action": "sandbox_exec", "mode": mode,
                                "outcome": "ok" if proc.returncode == 0 else "error",
                                "exit_code": proc.returncode})
    return tc.ok(stdout=proc.stdout, stderr=proc.stderr, exit_code=proc.returncode,
                  resource_usage={"mode": mode}, audit_entry_id=str(audit_path))


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))
