---
name: vm_lifecycle
category: hypervisor
agent: hypervisor_agent
protocol_version: 1.0
---

## Purpose
Create a VM from a verified cloud image, or clone, start, stop, reboot, snapshot and delete VMs on a KVM/libvirt hypervisor.

## Input Contract
- hypervisor (string, required) - a name from config/hypervisors.yaml
- vm_name (string, required) - letters, digits, '.', '_' or '-', starting with a letter or digit, max 63
- operation (enum: create|clone|start|stop|reboot|delete|snapshot, required)
- template (string, required for create/clone) - create: a name from config/vm_templates.yaml; clone: an existing shut-off VM; snapshot: optional snapshot name
- spec (map, required for create) - {vcpus: 1-64, memory_mb: 256-262144, disk_gb: 1-2000, network: libvirt network name (default "default")}
- ssh_keys (list, optional) - create: public SSH keys for the template's default user
- hostname (string, optional) - create: defaults to vm_name
- packages (list, optional) - create: packages installed on first boot
- runcmd (list, optional) - create: commands run on first boot (strings or argument lists)
- write_files (list, optional) - create: [{path, content, permissions}] written on first boot
- confirm (bool, required for delete) - must be true
- timeout_sec (int, optional) - create: overall budget, 60-3600, default 840

## Output Contract
- vm_id (string)
- state (string) - running | stopped | stopping | rebooting | deleted | unchanged
- snapshot_id (string, for snapshot)
- create also returns template, base_image (cached | downloaded), disk (pool/volume) and default_user

## Validation Rules
- vm_name, template, network, pool and snapshot names are plain names: they are passed to virsh / virt-install as arguments and inside option strings, so they may not start with '-' or contain path or ',' characters
- create: the template must exist and be verifiable (sha256 / sha512 pinned, or an https checksums_url); unverified images are refused before anything is downloaded
- create: spec sizes are whole numbers within the ranges above; a VM with that name must not exist
- delete requires confirm=true

## Retry Logic
- Nothing is retried: every operation changes state.

## Side Effects
- create: downloads the template image on the hypervisor host once (cached in the storage pool as toolshed-base-<template>.qcow2), creates the volume <vm_name>.qcow2 backed by it, defines and starts the VM with cloud-init. If a step fails, the temp directory and the VM's own volume are removed again; the cached base image stays.
- delete: force-stops, undefines and removes all of the VM's storage
- Audit entry and events via the runtime; the state registry records vm:<hypervisor>/<vm_name>

## Error Codes
- `ERR_INVALID_INPUT`: bad input, unknown hypervisor/template, checksum mismatch, a failed virsh / virt-install / download step (with its message)
- `ERR_PERMISSION_DENIED`: the runtime's permission check refused the call
- `ERR_TIMEOUT`: a step, or the VM reaching "running", exceeded the budget
- `ERR_NOT_IMPLEMENTED`: non-kvm hypervisor type, or virsh / virt-install / virt-clone / curl not available on the host

## Notes
- Everything runs on the hypervisor host through tc.run_backend - locally, or over SSH when the hypervisors.yaml entry sets `via: <machine>` (needed on Windows). No command goes through a shell.
- The base image is stored with `virsh vol-upload`, so the SSH user only needs libvirt access (group libvirt), not write access to the pool directory.
- cloud-init user-data is generated as JSON (valid YAML), so request values can't inject configuration. The default user gets passwordless sudo and no password; without ssh_keys nobody can log in.
- Host tools used by create: virsh, virt-install (3.0+ for --cloud-init), curl, sha256sum/sha512sum, mktemp, tee, stat, rm.
- Config keys: config/vm_templates.yaml (templates, storage_pool); hypervisors.yaml entries may set storage_pool.
- Integrates with: hypervisor_manager, vm_remote_access, state_registry
- Implementation: scripts/vm_lifecycle.py
