"""hypervisor_api plugin - wraps hypervisor_agent (hypervisor_manager, vm_lifecycle,
vm_remote_access). `hypervisor` is a name from config/hypervisors.yaml."""
from ._base import call, choose, require

SKILL = "hypervisor_api"


def list(hypervisor, actor=None):  # noqa: A001 - the spec names it list
    """`virsh list --all` rows."""
    require(SKILL, hypervisor=hypervisor)
    return call("hypervisor_manager", {"hypervisor": hypervisor, "operation": "list_vms"}, actor=actor)["vm_list"]


def power(hypervisor, vm, action, actor=None):
    """start | stop (graceful shutdown) | reboot; returns the reported state."""
    require(SKILL, hypervisor=hypervisor, vm=vm)
    choose(SKILL, "action", action, ("start", "stop", "reboot"))
    return call("vm_lifecycle", {"hypervisor": hypervisor, "vm_name": vm, "operation": action},
                actor=actor)["state"]


def clone(hypervisor, template, vm, spec=None, actor=None):
    require(SKILL, hypervisor=hypervisor, template=template, vm=vm)
    return call("vm_lifecycle", {"hypervisor": hypervisor, "vm_name": vm, "operation": "clone",
                                 "template": template, "spec": spec or {}}, actor=actor)


def snapshot(hypervisor, vm, name=None, actor=None):
    """Returns the snapshot name."""
    require(SKILL, hypervisor=hypervisor, vm=vm)
    return call("vm_lifecycle", {"hypervisor": hypervisor, "vm_name": vm, "operation": "snapshot",
                                 "template": name}, actor=actor)["snapshot_id"]


def console_url(hypervisor, vm, kind="vnc", actor=None):
    """vnc | spice | console address, or ssh_bridge for an SSH route into the VM."""
    require(SKILL, hypervisor=hypervisor, vm=vm)
    choose(SKILL, "kind", kind, ("vnc", "spice", "console", "ssh_bridge"))
    return call("vm_remote_access", {"hypervisor": hypervisor, "vm_name": vm, "access_type": kind},
                actor=actor)["connection_string"]
