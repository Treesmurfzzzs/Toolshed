---
name: vm_remote_access
category: hypervisor
agent: hypervisor_agent
protocol_version: 1.0
---

## Purpose
Retrieve console URL, VNC/SPICE details, or an SSH bridge into a VM.

## Input Contract
- hypervisor (string, required)
- vm_name (string, required)
- access_type (enum: console|vnc|spice|ssh_bridge, required)

## Output Contract
- connection_string (string)
- credentials_ref (string; reference only, never plaintext)
- expires_at (timestamp)

## Validation Rules
- vm must be in running state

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
- Integrates with: remote_shell
- Config keys: hypervisor.console_ttl_sec
- Implementation: scripts/vm_remote_access.py (KVM/libvirt via virsh)
