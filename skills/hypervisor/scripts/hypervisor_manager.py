#!/usr/bin/env python3
"""hypervisor_manager - list VMs / host stats / set metadata.
Reference backend: libvirt/KVM via the `virsh` CLI (hypervisors.yaml
type: kvm). Proxmox and vSphere backends are not yet implemented."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_lib"))
import toolshed_common as tc


def _virsh(hv, args, timeout=30):
    uri = hv.get("endpoint") or "qemu:///system"
    return tc.run_backend(hv, ["virsh", "-c", uri] + args, timeout=timeout)


def run(req):
    hv_name, operation = req.get("hypervisor"), req.get("operation")
    if operation not in ("list_vms", "host_stats", "set_metadata"):
        return tc.err(tc.ERR_INVALID_INPUT, f"unknown operation: {operation!r}")
    hv, get_err = tc.get_entry("hypervisors.yaml", "hypervisors", hv_name)
    if get_err:
        return tc.err(tc.ERR_INVALID_INPUT, get_err)
    if hv.get("type") != "kvm":
        return tc.err(tc.ERR_NOT_IMPLEMENTED, f"backend {hv.get('type')!r} not implemented; only 'kvm' (via virsh) is")
    missing = tc.backend_missing(hv, "virsh")
    if missing:
        return tc.err(tc.ERR_NOT_IMPLEMENTED, missing)

    if operation == "list_vms":
        out, err_out, code = _virsh(hv, ["list", "--all"])
        if code != 0:
            return tc.err(tc.ERR_INVALID_INPUT, err_out)
        return tc.ok(vm_list=out.splitlines()[2:], host_stats=None, ack=None)

    if operation == "host_stats":
        out, err_out, code = _virsh(hv, ["nodeinfo"])
        if code != 0:
            return tc.err(tc.ERR_INVALID_INPUT, err_out)
        return tc.ok(vm_list=None, host_stats=out, ack=None)

    if operation == "set_metadata":
        vm_name, metadata = req.get("vm_name"), req.get("metadata")
        if not vm_name or not metadata:
            return tc.err(tc.ERR_INVALID_INPUT, "vm_name and metadata are required for set_metadata")
        # Simplified metadata scheme: stores metadata as the domain description
        # via `virsh desc`. Full structured metadata would use `virsh metadata`
        # with a custom XML namespace - left for a later phase.
        out, err_out, code = _virsh(hv, ["desc", vm_name, str(metadata), "--config"])
        return tc.ok(vm_list=None, host_stats=None, ack={"vm_name": vm_name, "applied": code == 0})


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))
