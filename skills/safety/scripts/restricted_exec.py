#!/usr/bin/env python3
"""restricted_exec - run an allowlisted, read-only command with no shell.

Imported from the 13th State Hierarchy's Quaestor `shell` op
(quaestors/tools.py) and hardened: the original allowlisted `python`
(arbitrary code execution) and checked only argv[0] and bare path arguments,
so `find ... -exec` / `-delete` and `git diff --output=<path>` got through.
Here interpreters are off the default list, dangerous flags are refused per
command, and --flag=value paths are checked like any other path argument.

Rules: argument vector only (a `command` string is split with shlex); no
shell operators; argv[0] must be allowlisted (config/safety.yaml); git is
limited to read-only subcommands; every path-like argument must resolve
inside restricted_roots (default: local.sandbox_roots).
"""
import os, shlex, shutil, subprocess, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_lib"))
import toolshed_common as tc

DEFAULT_COMMANDS = ["ls", "cat", "head", "tail", "wc", "find", "grep", "echo", "pwd", "git",
                    "hostname", "whoami", "where", "which"]
DEFAULT_GIT = ["status", "log", "diff", "show", "branch", "ls-files", "rev-parse", "blame"]
OPERATORS = set(";|&`$><\n")
# Flags that turn a read-only command into a writer or a command runner.
DENIED_FLAGS = {
    "find": ("-exec", "-execdir", "-ok", "-okdir", "-delete", "-fprint", "-fprint0", "-fprintf", "-fls"),
    "git": ("--output", "--ext-diff", "-c", "--exec-path", "--git-dir", "--work-tree", "--upload-pack"),
}


def _roots(cfg):
    roots = cfg.get("restricted_roots") or []
    if not roots:
        roots = tc.load_config_section("local.yaml", "local").get("sandbox_roots") or [str(Path.home())]
    return [str(Path(r).expanduser()) for r in roots]


def _split(command):
    """shlex.split, except that on Windows a backslash is a path separator, not an escape."""
    lexer = shlex.shlex(command, posix=True)
    lexer.whitespace_split = True
    lexer.commenters = ""
    if os.name == "nt":
        lexer.escape = ""
    return list(lexer)


def run(req):
    cfg = tc.load_config_section("safety.yaml", "safety")
    argv = req.get("argv")
    if argv is None and req.get("command"):
        try:
            argv = _split(req["command"])
        except ValueError as e:
            return tc.err(tc.ERR_INVALID_INPUT, f"could not split command: {e}")
    if not isinstance(argv, list) or not argv or not all(isinstance(a, str) for a in argv):
        return tc.err(tc.ERR_INVALID_INPUT, "argv (non-empty list of strings) or command is required")

    allowed = cfg.get("restricted_commands") or DEFAULT_COMMANDS
    git_allowed = cfg.get("restricted_git_subcommands") or DEFAULT_GIT
    cmd = argv[0]
    if cmd not in allowed:
        return tc.err(tc.ERR_PERMISSION_DENIED, f"{cmd!r} is not allowlisted (config/safety.yaml). Allowed: {', '.join(allowed)}")
    if any(ch in OPERATORS for a in argv for ch in a):
        return tc.err(tc.ERR_PERMISSION_DENIED, "shell operators are not permitted - pass a plain argument vector")
    if cmd == "git" and (len(argv) < 2 or argv[1] not in git_allowed):
        return tc.err(tc.ERR_PERMISSION_DENIED, f"git is limited to: {', '.join(git_allowed)}")
    for flag in DENIED_FLAGS.get(cmd, ()):
        if any(a == flag or a.startswith(flag + "=") for a in argv[1:]):
            return tc.err(tc.ERR_PERMISSION_DENIED, f"{cmd} {flag} is refused (it writes files or runs commands)")

    roots = _roots(cfg)
    cwd = tc.contained(req.get("cwd") or roots[0], roots)
    if cwd is None or not cwd.is_dir():
        return tc.err(tc.ERR_PERMISSION_DENIED, f"cwd must be an existing directory inside {roots}")
    for arg in argv[1:]:
        if tc.is_path_like(arg):
            value = arg.split("=", 1)[1] if arg.startswith("-") else arg
            candidate = value if Path(value).expanduser().is_absolute() else str(cwd / value)
            if tc.contained(candidate, roots) is None:
                return tc.err(tc.ERR_PERMISSION_DENIED, f"argument {arg!r} escapes {roots}")

    exe = shutil.which(cmd)
    if exe is None:
        return tc.err(tc.ERR_NOT_IMPLEMENTED, f"{cmd!r} is not available on this machine")
    timeout = min(int(req.get("timeout_sec") or cfg.get("restricted_timeout_sec", 30)), 120)
    start = time.time()
    try:
        proc = subprocess.run([exe] + argv[1:], cwd=str(cwd), capture_output=True, text=True,
                              errors="replace", timeout=timeout, shell=False)
    except subprocess.TimeoutExpired:
        return tc.err(tc.ERR_TIMEOUT, f"command exceeded {timeout}s")
    return tc.ok(stdout=proc.stdout[-20000:], stderr=proc.stderr[-4000:], exit_code=proc.returncode,
                 duration_ms=int((time.time() - start) * 1000), cwd=str(cwd))


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))
