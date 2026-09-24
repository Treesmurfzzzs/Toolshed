---
name: vm_lifecycle
category: hypervisor
agent: hypervisor_agent
protocol_version: 1.0
---

## Purpose
Create/clone/start/stop/delete/snapshot VMs; polls for state transitions.

## Input Contract
- hypervisor (string, required)
- vm_name (string, required except create)
- operation (enum: create|clone|start|stop|reboot|delete|snapshot, required)
- template (string, required for create/clone)
- spec (cpu/mem/disk map, required for create/clone)
- timeout_sec (int, optional)

## Output Contract
- vm_id (string)
- state (string)
- snapshot_id (string, for snapshot op)

## Validation Rules
- create/clone gated by resource_allocator.can_fit()
- delete requires an explicit confirm flag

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
- Integrates with: hypervisor_manager, state_registry, resource_allocator
- Config keys: hypervisor.default_timeouts, hypervisor.vm_naming_pattern
- Implementation: scripts/vm_lifecycle.py (KVM/libvirt via virsh+virt-clone; create from template not yet implemented, use clone)
