---
name: permission_guard
category: safety
agent: safety_agent
protocol_version: 1.0
---

## Purpose
Check an action against the permission matrix/ACLs; returns allow/deny with reason.

## Input Contract
- actor (string, required)
- action (string, required; skill or agent name)
- target (string, required; machine/vm/cluster id)
- context (map, optional)

## Output Contract
- decision (enum: allow|deny)
- reason (string)

## Validation Rules
- consults permissions.yaml; any unmatched rule defaults to deny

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
- Integrates with: audit_logger, called by every agent
- Config keys: permissions.yaml
- Implementation: scripts/permission_guard.py (requires PyYAML; fails closed/deny without it)
