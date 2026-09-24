---
name: hypervisor_manager
category: hypervisor
agent: hypervisor_agent
protocol_version: 1.0
---

## Purpose
List VMs, query host resources, and set VM metadata across KVM/Proxmox/vSphere.

## Input Contract
- hypervisor (string, required; key into hypervisors.yaml)
- operation (enum: list_vms|host_stats|set_metadata, required)
- vm_name (string, required for set_metadata)
- metadata (map, required for set_metadata)

## Output Contract
- vm_list | host_stats | ack

## Validation Rules
- hypervisor must exist in hypervisors.yaml

## Retry Logic
- Transient errors: up to 3 attempts, exponential backoff.
- Permanent errors: fail immediately with reason.

## Side Effects
- Event emitted: `skill.action_performed`
- Audit entry: logged with timestamp, user, outcome.

## Error Codes
- `ERR_INVALID_INPUT`: Input validation failed.
- `ERR_PERMISSION_DENIED`: ACL check failed.
- `ERR_TIMEOUT`: Operation exceeded timeout.

## Notes
- Integrates with: vm_lifecycle
- Config keys: hypervisors.yaml
- Implementation: scripts/hypervisor_manager.py (KVM/libvirt via virsh; Proxmox/vSphere not yet implemented)
