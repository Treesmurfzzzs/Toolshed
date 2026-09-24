#!/usr/bin/env python3
"""terminal_exec - run a shell command locally. See skills/local/terminal_exec.md."""
import os, re, subprocess, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_lib"))
import toolshed_common as tc


def run(req):
    command = req.get("command")
    if not command:
        return tc.err(tc.ERR_INVALID_INPUT, "command is required")
    cwd = req.get("cwd")
    timeout_sec = req.get("timeout_sec", 30)
    env_override = req.get("env")

    cfg = tc.load_config_section("local.yaml", "local")
    max_timeout = cfg.get("max_exec_timeout", 30)
    if timeout_sec > max_timeout:
        return tc.err(tc.ERR_INVALID_INPUT, f"timeout_sec exceeds local.max_exec_timeout ({max_timeout})")
    for pattern in cfg.get("denylist_patterns", []) or []:
        if re.search(pattern, command):
            return tc.err(tc.ERR_PERMISSION_DENIED, f"command matches denylist pattern: {pattern}")

    env = {**os.environ, **env_override} if env_override else None
    start = time.time()
    try:
        proc = subprocess.run(command, shell=True, cwd=cwd, env=env,
                               capture_output=True, text=True, timeout=timeout_sec)
    except subprocess.TimeoutExpired:
        return tc.err(tc.ERR_TIMEOUT, f"command exceeded {timeout_sec}s")
    duration_ms = int((time.time() - start) * 1000)
    return tc.ok(stdout=proc.stdout, stderr=proc.stderr, exit_code=proc.returncode, duration_ms=duration_ms)


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))
