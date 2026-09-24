---
name: system_profile
category: local
agent: local_agent
protocol_version: 1.0
---

## Purpose
Snapshot CPU, memory, disk, network, and uptime for the local machine.

## Input Contract
- fields (list, optional; one or more of cpu|mem|disk|net|uptime, default all)

## Output Contract
- profile (JSON snapshot keyed by requested field)

## Validation Rules
- fields restricted to the known whitelist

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
- Integrates with: resource_allocator
- Config keys: local.profile_cache_ttl_sec
- Implementation: scripts/system_profile.py (uses psutil if installed, stdlib /proc fallback otherwise)
