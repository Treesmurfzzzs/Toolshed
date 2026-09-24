"""Toolshed plugins (Phase 7): named Python functions over the Toolshed runtime.

    import sys; sys.path.insert(0, r"C:/path/to/Toolshed")
    from plugins import terminal, filesystem, remote_access, hypervisor_api, cluster_api

    terminal.exec("dir")                                  # {"stdout": ..., "exit_code": 0, ...}
    filesystem.write("D:/toolshed_sandbox/a.txt", "hi")
    remote_access.exec("wsl-ubuntu", "uname -a")
    hypervisor_api.power("wsl-kvm", "toolshed-test", "start")

Every function goes through toolshed_runtime.dispatch(): the permission
check, routing, idempotent-only retries and the audit trail apply exactly as
for `toolshed.py run`. A plugin adds convenience - named functions, argument
checks before anything runs, readable errors - never authority.

Failures raise plugins.ToolshedError (.code, .message, .hint, .meta).
One file per plugin; each wraps the skills its spec (plugins/<name>.md) lists.
"""
from ._base import ToolshedError  # noqa: F401
