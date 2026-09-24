"""terminal plugin - wraps local_agent.terminal_exec, process_manager and session_dispatch."""
from ._base import call, choose, require

SKILL = "terminal"


def exec(command, cwd=None, timeout_sec=None, untrusted=False, actor=None):
    """Run a short shell command and return {stdout, stderr, exit_code, duration_ms}.
    untrusted=True routes it to Docker, or to restricted_exec when Docker isn't there."""
    require(SKILL, command=command)
    return call("terminal_exec", {"command": command, "cwd": cwd, "timeout_sec": timeout_sec},
                actor=actor, untrusted=untrusted)


def stream(command, title=None, cwd=None, actor=None):
    """Open the command in its own terminal window, for output you want to watch live."""
    require(SKILL, command=command)
    return call("session_dispatch", {"command": command, "intent": title or command, "cwd": cwd,
                                     "explicit_request": "terminal"}, actor=actor)


def background(command, actor=None):
    """Start a detached process; returns its pid (use kill() to stop it)."""
    require(SKILL, command=command)
    return call("process_manager", {"operation": "start", "target": command}, actor=actor)["pid"]


def status(pid, actor=None):
    """'running' or 'not_found'."""
    require(SKILL, pid=pid)
    return call("process_manager", {"operation": "status", "target": str(pid)}, actor=actor)["state"]


def kill(pid, signal="SIGTERM", actor=None):
    """Stop a process Toolshed started (the whole tree on Windows). Returns its final state."""
    require(SKILL, pid=pid)
    choose(SKILL, "signal", signal, ("SIGTERM", "SIGKILL"))
    return call("process_manager", {"operation": "signal", "target": str(pid), "signal": signal},
                actor=actor)["state"]
