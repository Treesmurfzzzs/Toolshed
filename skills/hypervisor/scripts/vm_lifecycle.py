#!/usr/bin/env python3
"""vm_lifecycle - create/clone/start/stop/delete/snapshot VMs.
Reference backend: libvirt/KVM via `virsh` / `virt-clone` (type: kvm).
`create` from a template needs virt-install with a defined template/spec
mapping that isn't configured yet - use `clone` from an existing template
VM until that's added."""
import sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_lib"))
import toolshed_common as tc


def _virsh(hv, args, timeout=60):
    uri = hv.get("endpoint") or "qemu:///system"
    return tc.run_backend(hv, ["virsh", "-c", uri] + args, timeout=timeout)


def run(req):
    hv_name, vm_name, operation = req.get("hypervisor"), req.get("vm_name"), req.get("operation")
    if operation not in ("create", "clone", "start", "stop", "reboot", "delete", "snapshot"):
        return tc.err(tc.ERR_INVALID_INPUT, f"unknown operation: {operation!r}")
    hv, get_err = tc.get_entry("hypervisors.yaml", "hypervisors", hv_name)
    if get_err:
        return tc.err(tc.ERR_INVALID_INPUT, get_err)
    if hv.get("type") != "kvm":
        return tc.err(tc.ERR_NOT_IMPLEMENTED, f"backend {hv.get('type')!r} not implemented; only 'kvm' is")
    missing = tc.backend_missing(hv, "virsh")
    if missing:
        return tc.err(tc.ERR_NOT_IMPLEMENTED, missing)

    if operation == "create":
        return tc.err(tc.ERR_NOT_IMPLEMENTED,
                       "create requires virt-install with a template/spec mapping not yet configured; use 'clone' instead")

    if operation == "clone":
        template, spec = req.get("template"), req.get("spec")
        if not template or not vm_name:
            return tc.err(tc.ERR_INVALID_INPUT, "template and vm_name are required for clone")
        missing = tc.backend_missing(hv, "virt-clone")
        if missing:
            return tc.err(tc.ERR_NOT_IMPLEMENTED, missing)
        uri = hv.get("endpoint") or "qemu:///system"
        out, err_out, code = tc.run_backend(hv, ["virt-clone", "--connect", uri, "--original", template,
                                          "--name", vm_name, "--auto-clone"], timeout=300)
        if code != 0:
            return tc.err(tc.ERR_INVALID_INPUT, err_out or out)
        return tc.ok(vm_id=vm_name, state="stopped", snapshot_id=None)

    if not vm_name:
        return tc.err(tc.ERR_INVALID_INPUT, "vm_name is required")

    if operation == "start":
        out, err_out, code = _virsh(hv, ["start", vm_name])
        return tc.ok(vm_id=vm_name, state="running", snapshot_id=None) if code == 0 else tc.err(tc.ERR_INVALID_INPUT, err_out)

    if operation == "stop":
        out, err_out, code = _virsh(hv, ["shutdown", vm_name])
        return tc.ok(vm_id=vm_name, state="stopping", snapshot_id=None) if code == 0 else tc.err(tc.ERR_INVALID_INPUT, err_out)

    if operation == "reboot":
        out, err_out, code = _virsh(hv, ["reboot", vm_name])
        return tc.ok(vm_id=vm_name, state="rebooting", snapshot_id=None) if code == 0 else tc.err(tc.ERR_INVALID_INPUT, err_out)

    if operation == "delete":
        if not req.get("confirm"):
            return tc.err(tc.ERR_INVALID_INPUT, "delete requires confirm=true")
        _virsh(hv, ["destroy", vm_name])  # best-effort force-stop first
        out, err_out, code = _virsh(hv, ["undefine", vm_name, "--remove-all-storage"])
        return tc.ok(vm_id=vm_name, state="deleted", snapshot_id=None) if code == 0 else tc.err(tc.ERR_INVALID_INPUT, err_out)

    if operation == "snapshot":
        snap_name = req.get("template") or f"{vm_name}-snap-{int(time.time())}"
        out, err_out, code = _virsh(hv, ["snapshot-create-as", vm_name, snap_name])
        return tc.ok(vm_id=vm_name, state="unchanged", snapshot_id=snap_name) if code == 0 else tc.err(tc.ERR_INVALID_INPUT, err_out)


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))
