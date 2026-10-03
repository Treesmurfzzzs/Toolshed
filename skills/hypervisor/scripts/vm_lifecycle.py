#!/usr/bin/env python3
"""vm_lifecycle - create/clone/start/stop/reboot/delete/snapshot VMs.
Reference backend: libvirt/KVM via `virsh` / `virt-install` / `virt-clone` (type: kvm).

`create` builds a VM from a cloud image named in config/vm_templates.yaml:

  1. the image is downloaded once per template ON THE HYPERVISOR HOST (which may be
     reached over SSH via `via:`), verified against a pinned sha256 or the distro's
     published checksum file, and stored in the libvirt storage pool with `virsh
     vol-upload` - so no filesystem permissions on the pool directory are needed;
  2. the VM gets its own qcow2 volume backed by that base image;
  3. cloud-init user-data is written as JSON (valid YAML), so request values can't
     inject configuration;
  4. `virt-install --import` defines and starts it.

Nothing is run through a shell: every step is an argument vector handed to
tc.run_backend(). Unverified templates are refused. If a step fails, the temp
directory and the VM's own volume are removed again (the cached base image stays).
"""
import json
import re
import sys
import time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_lib"))
import toolshed_common as tc

OPS = ("create", "clone", "start", "stop", "reboot", "delete", "snapshot")
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,62}$")          # never starts with "-", no path or "," characters
HOSTNAME = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?$")
PACKAGE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9+._:-]{0,99}$")
SSH_KEY = re.compile(r"^(ssh-(rsa|ed25519|dss)|ecdsa-sha2-nistp(256|384|521)|sk-[a-z0-9@.-]+) [A-Za-z0-9+/=]+( [\x20-\x7e]{0,200})?$")
HEX = {"sha256": re.compile(r"^[0-9a-f]{64}$"), "sha512": re.compile(r"^[0-9a-f]{128}$")}
TMP_DIR = re.compile(r"^/tmp/toolshed-vm\.[A-Za-z0-9]{6,12}$")
SPEC_LIMITS = {"vcpus": (1, 64), "memory_mb": (256, 262144), "disk_gb": (1, 2000)}
MAX_IMAGE_BYTES = 8 * 1024 ** 3
MAX_USER_DATA = 64 * 1024
DEFAULT_BUDGET = 840            # the runtime allows this skill 900s when no timeout_sec is given


def _virsh(hv, args, timeout=60):
    uri = hv.get("endpoint") or "qemu:///system"
    return tc.run_backend(hv, ["virsh", "-c", uri] + args, timeout=timeout)


class Step(Exception):
    """A create step failed; carries the error envelope."""

    def __init__(self, code, message):
        super().__init__(message)
        self.result = tc.err(code, message)


def _host(hv, args, what, timeout=60, input_text=None):
    """Run a command on the hypervisor host; raise Step on failure."""
    out, err, code = tc.run_backend(hv, args, timeout=timeout, input_text=input_text)
    if code == -1:
        raise Step(tc.ERR_TIMEOUT, f"{what} timed out after {int(timeout)}s")
    if code == 127:
        raise Step(tc.ERR_NOT_IMPLEMENTED, f"{what}: {args[0]} is not available on the hypervisor host ({err.strip()})")
    if code != 0:
        raise Step(tc.ERR_INVALID_INPUT, f"{what} failed: {(err or out).strip()[-600:]}")
    return out


# ---------------------------------------------------------------- templates

def load_templates():
    data = tc.load_config_section("vm_templates.yaml") or {}
    return {t["name"]: t for t in data.get("vm_templates") or [] if isinstance(t, dict) and t.get("name")}, data


def _checksum_plan(template):
    """('pinned', algo, hex) or ('published', algo, sums_url, filename), else raise ValueError."""
    for algo in ("sha256", "sha512"):
        value = str(template.get(algo) or "").lower()
        if value:
            if not HEX[algo].match(value):
                raise ValueError(f"template {template['name']}: {algo} must be "
                                 f"{64 if algo == 'sha256' else 128} hex characters")
            return "pinned", algo, value
    sums_url = template.get("checksums_url")
    if sums_url:
        algo = template.get("checksum_algo", "sha256")
        if algo not in HEX or not str(sums_url).startswith("https://"):
            raise ValueError(f"template {template['name']}: checksums_url must be https and checksum_algo sha256|sha512")
        return "published", algo, sums_url, str(template["url"]).rsplit("/", 1)[-1]
    raise ValueError(f"template {template['name']} has no sha256/sha512 or checksums_url in vm_templates.yaml - "
                     f"unverified images are refused")


def parse_checksums(text, filename, algo):
    """The hash for filename from a SHA256SUMS-style ('<hex> [*]name') or BSD-style
    ('SHA256 (name) = <hex>') listing, else None."""
    for line in text.splitlines():
        line = line.strip()
        bsd = re.match(r"^(SHA256|SHA512) \((.+)\) = ([0-9a-fA-F]+)$", line)
        if bsd:
            if bsd.group(2) == filename and bsd.group(1).lower() == algo and HEX[algo].match(bsd.group(3).lower()):
                return bsd.group(3).lower()
            continue
        parts = line.split()
        if len(parts) == 2 and parts[1].lstrip("*") == filename and HEX[algo].match(parts[0].lower()):
            return parts[0].lower()
    return None


# ---------------------------------------------------------------- request validation

def _validated_create(req, vm_name):
    spec = req.get("spec") or {}
    if not isinstance(spec, dict):
        raise ValueError("spec must be a map with vcpus, memory_mb and disk_gb")
    sizes = {}
    for key, (low, high) in SPEC_LIMITS.items():
        value = spec.get(key)
        if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
            raise ValueError(f"spec.{key} must be a whole number from {low} to {high}")
        sizes[key] = value
    network = spec.get("network", "default")
    if not isinstance(network, str) or not NAME.match(network):
        raise ValueError("spec.network must be a libvirt network name")
    hostname = req.get("hostname") or vm_name
    if not isinstance(hostname, str) or not HOSTNAME.match(hostname):
        raise ValueError("hostname must be letters, digits and '-' (1-63 characters)")

    def strings(key, pattern, what):
        values = req.get(key) or []
        if not isinstance(values, list) or len(values) > 50 or \
                not all(isinstance(v, str) and pattern.match(v.strip()) for v in values):
            raise ValueError(f"{key} must be a list of up to 50 {what}")
        return [v.strip() for v in values]

    ssh_keys = strings("ssh_keys", SSH_KEY, "public SSH keys")
    packages = strings("packages", PACKAGE, "package names")
    runcmd = req.get("runcmd") or []
    if not isinstance(runcmd, list) or len(runcmd) > 50 or not all(
            isinstance(c, str) or (isinstance(c, list) and all(isinstance(a, str) for a in c)) for c in runcmd):
        raise ValueError("runcmd must be a list of up to 50 commands (strings or argument lists)")
    write_files = []
    for item in req.get("write_files") or []:
        if not isinstance(item, dict) or not isinstance(item.get("path"), str) or not item["path"].startswith("/") \
                or not isinstance(item.get("content"), str):
            raise ValueError("write_files entries need an absolute path and string content")
        entry = {"path": item["path"], "content": item["content"]}
        if item.get("permissions") is not None:
            if not re.match(r"^0?[0-7]{3}$", str(item["permissions"])):
                raise ValueError("write_files permissions must look like 0644")
            entry["permissions"] = str(item["permissions"])
        write_files.append(entry)
    return sizes, network, hostname, ssh_keys, packages, runcmd, write_files


def build_user_data(user, hostname, ssh_keys, packages, runcmd, write_files):
    """cloud-config as JSON - a YAML subset, so no value can break out of its field."""
    config = {"hostname": hostname,
              "users": [{"name": user, "sudo": "ALL=(ALL) NOPASSWD:ALL", "shell": "/bin/bash", "lock_passwd": True,
                         "ssh_authorized_keys": ssh_keys}]}
    for key, value in (("packages", packages), ("runcmd", runcmd), ("write_files", write_files)):
        if value:
            config[key] = value
    return "#cloud-config\n" + json.dumps(config, indent=2) + "\n"


# ---------------------------------------------------------------- create

def _ensure_base_image(hv, pool, template, tmp, deadline):
    """Make sure the verified base image for a template is a volume in the pool; return its volume name."""
    base = f"toolshed-base-{template['name']}.qcow2"
    _, _, code = _virsh(hv, ["vol-info", "--pool", pool, base])
    if code == 0:
        return base, "cached"
    plan = _checksum_plan(template)
    algo = plan[1]
    if plan[0] == "pinned":
        expected = plan[2]
    else:
        listing = _host(hv, ["curl", "-fsSL", "--proto", "=https", "--max-filesize", "1048576", plan[2]],
                        "fetching the published checksums", timeout=60)
        expected = parse_checksums(listing, plan[3], algo)
        if not expected:
            raise Step(tc.ERR_INVALID_INPUT, f"{plan[3]} is not listed in {plan[2]}")
    image = f"{tmp}/image"
    _host(hv, ["curl", "-fL", "--proto", "=https", "--proto-redir", "=https", "--max-filesize", str(MAX_IMAGE_BYTES),
               "-sS", "-o", image, template["url"]],
          f"downloading {template['name']}", timeout=max(60, deadline - time.monotonic()))
    actual = _host(hv, [f"{algo}sum", image], "hashing the image", timeout=300).split()[0].lower()
    if actual != expected:
        raise Step(tc.ERR_INVALID_INPUT, f"{template['name']}: checksum mismatch - expected {expected}, got {actual}; "
                                         f"the image was not used")
    size = _host(hv, ["stat", "-c", "%s", image], "sizing the image").strip()
    if not size.isdigit():
        raise Step(tc.ERR_INVALID_INPUT, f"unexpected image size {size!r}")
    out, err, code = _virsh(hv, ["vol-create-as", pool, base, size, "--format", "qcow2"])
    if code != 0:
        raise Step(tc.ERR_INVALID_INPUT, f"creating the base volume failed: {(err or out).strip()}")
    out, err, code = _virsh(hv, ["vol-upload", "--pool", pool, base, image], timeout=600)
    if code != 0:
        _virsh(hv, ["vol-delete", "--pool", pool, base])
        raise Step(tc.ERR_INVALID_INPUT, f"storing the base image failed: {(err or out).strip()}")
    return base, "downloaded"


def create_vm(hv, vm_name, req):
    templates, config = load_templates()
    template = templates.get(req.get("template"))
    if template is None:
        return tc.err(tc.ERR_INVALID_INPUT, f"template {req.get('template')!r} is not in config/vm_templates.yaml "
                                            f"(have: {', '.join(sorted(templates)) or 'none'})")
    try:
        _checksum_plan(template)                                   # refuse unverified templates before doing anything
        if not str(template.get("url", "")).startswith("https://"):
            raise ValueError(f"template {template['name']}: url must be https")
        sizes, network, hostname, ssh_keys, packages, runcmd, write_files = _validated_create(req, vm_name)
        pool = str(hv.get("storage_pool") or config.get("storage_pool") or "default")
        if not NAME.match(pool):
            raise ValueError("storage_pool must be a libvirt pool name")
        user = str(template.get("default_user") or "ubuntu")
        if not NAME.match(user):
            raise ValueError(f"template {template['name']}: default_user must be a plain user name")
        budget = req.get("timeout_sec")
        budget = budget if isinstance(budget, int) and not isinstance(budget, bool) and 60 <= budget <= 3600 \
            else DEFAULT_BUDGET
        user_data = build_user_data(user, hostname, ssh_keys, packages, runcmd, write_files)
        if len(user_data.encode("utf-8")) > MAX_USER_DATA:
            raise ValueError("cloud-init data exceeds 64 KB")
    except ValueError as e:
        return tc.err(tc.ERR_INVALID_INPUT, str(e))

    missing = tc.backend_missing(hv, "virt-install")
    if missing:
        return tc.err(tc.ERR_NOT_IMPLEMENTED, missing)
    _, _, code = _virsh(hv, ["dominfo", vm_name])
    if code == 0:
        return tc.err(tc.ERR_INVALID_INPUT, f"a VM named {vm_name!r} already exists")

    deadline = time.monotonic() + budget - 30                      # keep time to clean up and report
    disk, tmp, disk_created = f"{vm_name}.qcow2", None, False
    try:
        tmp = _host(hv, ["mktemp", "-d", "/tmp/toolshed-vm.XXXXXXXX"], "creating a temp directory").strip()
        if not TMP_DIR.match(tmp):
            raise Step(tc.ERR_INVALID_INPUT, f"unexpected temp directory {tmp!r}")
        base, image_source = _ensure_base_image(hv, pool, template, tmp, deadline)
        out, err, code = _virsh(hv, ["vol-create-as", pool, disk, f"{sizes['disk_gb']}G", "--format", "qcow2",
                                     "--backing-vol", base, "--backing-vol-format", "qcow2"])
        if code != 0:
            raise Step(tc.ERR_INVALID_INPUT, f"creating the VM disk failed: {(err or out).strip()}")
        disk_created = True
        _host(hv, ["tee", f"{tmp}/user-data"], "writing cloud-init user-data", input_text=user_data)
        _host(hv, ["tee", f"{tmp}/meta-data"], "writing cloud-init meta-data",
              input_text=f"instance-id: {vm_name}\nlocal-hostname: {hostname}\n")
        uri = hv.get("endpoint") or "qemu:///system"
        _host(hv, ["virt-install", "--connect", uri, "--name", vm_name,
                   "--memory", str(sizes["memory_mb"]), "--vcpus", str(sizes["vcpus"]),
                   "--disk", f"vol={pool}/{disk},bus=virtio", "--import",
                   "--os-variant", str(template.get("os_variant") or "generic"),
                   "--network", f"network={network}", "--graphics", "none", "--noautoconsole",
                   "--cloud-init", f"user-data={tmp}/user-data,meta-data={tmp}/meta-data"],
              "virt-install", timeout=max(60, deadline - time.monotonic()))
        state = "unknown"
        while True:                                                # always look at least once
            out, _, code = _virsh(hv, ["domstate", vm_name])
            state = out.strip() if code == 0 else state
            if state == "running":
                break
            if time.monotonic() >= deadline:
                return tc.err(tc.ERR_TIMEOUT,
                              f"VM {vm_name} was defined but is {state!r}, not running, within {budget}s")
            time.sleep(2)
        return tc.ok(vm_id=vm_name, state="running", snapshot_id=None, template=template["name"],
                     base_image=image_source, disk=f"{pool}/{disk}", default_user=user)
    except Step as failed:
        if disk_created:                                           # leave nothing half-made behind
            _virsh(hv, ["undefine", vm_name])
            _virsh(hv, ["vol-delete", "--pool", pool, disk])
        return failed.result
    finally:
        if tmp and TMP_DIR.match(tmp):
            tc.run_backend(hv, ["rm", "-rf", "--", tmp], timeout=60)


# ---------------------------------------------------------------- operations

def run(req):
    hv_name, vm_name, operation = req.get("hypervisor"), req.get("vm_name"), req.get("operation")
    if operation not in OPS:
        return tc.err(tc.ERR_INVALID_INPUT, f"unknown operation: {operation!r}")
    hv, get_err = tc.get_entry("hypervisors.yaml", "hypervisors", hv_name)
    if get_err:
        return tc.err(tc.ERR_INVALID_INPUT, get_err)
    if hv.get("type") != "kvm":
        return tc.err(tc.ERR_NOT_IMPLEMENTED, f"backend {hv.get('type')!r} not implemented; only 'kvm' is")
    # Names reach virsh / virt-install as arguments and inside option strings (--disk vol=pool/name):
    # plain names only, so one can't be read as an option or a path.
    if not isinstance(vm_name, str) or not NAME.match(vm_name):
        return tc.err(tc.ERR_INVALID_INPUT, "vm_name is required: letters, digits, '.', '_' or '-', "
                                            "starting with a letter or digit (max 63)")
    missing = tc.backend_missing(hv, "virsh")
    if missing:
        return tc.err(tc.ERR_NOT_IMPLEMENTED, missing)

    if operation == "create":
        return create_vm(hv, vm_name, req)

    if operation == "clone":
        template = req.get("template")
        if not isinstance(template, str) or not NAME.match(template):
            return tc.err(tc.ERR_INVALID_INPUT, "template (the name of an existing, shut-off VM) is required for clone")
        missing = tc.backend_missing(hv, "virt-clone")
        if missing:
            return tc.err(tc.ERR_NOT_IMPLEMENTED, missing)
        uri = hv.get("endpoint") or "qemu:///system"
        out, err_out, code = tc.run_backend(hv, ["virt-clone", "--connect", uri, "--original", template,
                                          "--name", vm_name, "--auto-clone"], timeout=300)
        if code != 0:
            return tc.err(tc.ERR_INVALID_INPUT, err_out or out)
        return tc.ok(vm_id=vm_name, state="stopped", snapshot_id=None)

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
        if not isinstance(snap_name, str) or not NAME.match(snap_name):
            return tc.err(tc.ERR_INVALID_INPUT, "snapshot name (template) must be a plain name")
        out, err_out, code = _virsh(hv, ["snapshot-create-as", vm_name, snap_name])
        return tc.ok(vm_id=vm_name, state="unchanged", snapshot_id=snap_name) if code == 0 else tc.err(tc.ERR_INVALID_INPUT, err_out)


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))
