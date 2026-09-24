"""filesystem plugin - wraps local_agent.filesystem_ops (and remote_filesystem when machine= is given).

Local paths must sit inside local.sandbox_roots; remote paths are whatever the
machine's SSH user may touch."""
from ._base import call, require

SKILL = "filesystem"


def _op(operation, path, machine, actor, **extra):
    require(SKILL, path=path)
    if machine:
        return call("remote_filesystem", {"machine": machine, "operation": operation, "path": path, **extra},
                    actor=actor)
    return call("filesystem_ops", {"operation": operation, "path": path, **extra}, actor=actor)


def read(path, machine=None, actor=None):
    """File contents as text (UTF-8)."""
    return _op("read", path, machine, actor)["data"]


def write(path, content, machine=None, actor=None):
    """Write text; returns the number of bytes written."""
    if content is None:
        require(SKILL, content=None)
    return _op("write", path, machine, actor, content=content)["bytes_affected"]


def list(path, machine=None, actor=None):  # noqa: A001 - the spec names it list
    """Local: [{name, type, size}]. Remote: `ls -la` lines."""
    return _op("list", path, machine, actor)["data"]


def stat(path, machine=None, actor=None):
    return _op("stat", path, machine, actor)["data"]


def delete(path, recursive=False, machine=None, actor=None):
    _op("delete", path, machine, actor, recursive=recursive)
