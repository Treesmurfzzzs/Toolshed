"""remote_access plugin - wraps remote_agent (remote_shell, remote_filesystem,
remote_service_manager, remote_monitor). `machine` is a name from config/machines.yaml."""
from ._base import call, choose, require

SKILL = "remote_access"


def exec(machine, command, timeout_sec=None, actor=None):
    """Run a command over SSH; returns {stdout, stderr, exit_code}. A non-zero exit is not an error."""
    require(SKILL, machine=machine, command=command)
    return call("remote_shell", {"machine": machine, "command": command, "timeout_sec": timeout_sec}, actor=actor)


def read(machine, path, actor=None):
    require(SKILL, machine=machine, path=path)
    return call("remote_filesystem", {"machine": machine, "operation": "read", "path": path}, actor=actor)["data"]


def write(machine, path, content, actor=None):
    require(SKILL, machine=machine, path=path, content=content)
    return call("remote_filesystem", {"machine": machine, "operation": "write", "path": path, "content": content},
                actor=actor)["bytes_affected"]


def service(machine, name, action="status", actor=None):
    """systemd service control; returns running | stopped | starting | stopping | failed | unknown."""
    require(SKILL, machine=machine, name=name)
    choose(SKILL, "action", action, ("start", "stop", "restart", "status"))
    return call("remote_service_manager", {"machine": machine, "service": name, "action": action},
                actor=actor)["service_state"]


def metrics(machine, actor=None):
    """uptime / free -m / df -h snapshot as text."""
    require(SKILL, machine=machine)
    return call("remote_monitor", {"machine": machine, "mode": "metrics"}, actor=actor)["metrics_snapshot"]
