---
name: sandbox_exec
category: safety
agent: safety_agent
protocol_version: 1.0
---

## Purpose
Run a command inside a restricted container/VM; kills on timeout; emits audit entry.

## Input Contract
- command (string, required)
- resource_limits (cpu/mem/disk map, optional)
- timeout_sec (int, required)

## Output Contract
- stdout (string)
- stderr (string)
- exit_code (int)
- resource_usage
- audit_entry_id (string)

## Validation Rules
- always routed through permission_guard first
- timeout_sec capped by `safety.max_sandbox_timeout`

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
- Integrates with: terminal_exec, audit_logger
- Config keys: safety.sandbox_image, safety.max_sandbox_timeout
- Implementation: scripts/sandbox_exec.py (Docker only; without a reachable Docker it fails closed with
  ERR_NOT_IMPLEMENTED and never runs the command on the host - use restricted_exec for read-only commands)
