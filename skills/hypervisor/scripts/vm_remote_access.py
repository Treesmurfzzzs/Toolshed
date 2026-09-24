#!/usr/bin/env python3
"""vm_remote_access - console URL / VNC-SPICE details / SSH bridge into a VM.
Reference backend: libvirt/KVM via `virsh` (type: kvm)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_lib"))
import toolshed_common as tc


def _virsh(hv, args, timeout=30):
    uri = hv.get("endpoint") or "qemu:///system"
    return tc.run_backend(hv, ["virsh", "-c", uri] + args, timeout=timeout)


def run(req):
    hv_name, vm_name, access_type = req.get("hypervisor"), req.get("vm_name"), req.get("access_type")
    if access_type not in ("console", "vnc", "spice", "ssh_bridge"):
        return tc.err(tc.ERR_INVALID_INPUT, f"unknown access_type: {access_type!r}")
    hv, get_err = tc.get_entry("hypervisors.yaml", "hypervisors", hv_name)
    if get_err:
        return tc.err(tc.ERR_INVALID_INPUT, get_err)
    if hv.get("type") != "kvm":
        return tc.err(tc.ERR_NOT_IMPLEMENTED, f"backend {hv.get('type')!r} not implemented; only 'kvm' is")
    if not vm_name:
        return tc.err(tc.ERR_INVALID_INPUT, "vm_name is required")
    missing = tc.backend_missing(hv, "virsh")
    if missing:
        return tc.err(tc.ERR_NOT_IMPLEMENTED, missing)

    if access_type in ("vnc", "spice", "console"):
        out, err_out, code = _virsh(hv, ["domdisplay", vm_name])
        if code != 0:
            return tc.err(tc.ERR_INVALID_INPUT, err_out or "VM may not be running")
        return tc.ok(connection_string=out.strip(), credentials_ref=None, expires_at=None)

    out, err_out, code = _virsh(hv, ["domifaddr", vm_name])
    if code != 0 or not out.strip():
        return tc.err(tc.ERR_INVALID_INPUT, "could not determine VM IP address (domifaddr empty)")
    ip = None
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 4 and "/" in parts[-1]:
            ip = parts[-1].split("/")[0]
            break
    if not ip:
        return tc.err(tc.ERR_INVALID_INPUT, "could not parse VM IP from domifaddr output")
    return tc.ok(connection_string=f"ssh <user>@{ip}", credentials_ref=f"vm:{vm_name}", expires_at=None)


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))
