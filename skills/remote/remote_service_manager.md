---
name: remote_service_manager
category: remote
agent: remote_agent
protocol_version: 1.0
---

## Purpose
Start/stop/restart remote services via systemctl, service, or Windows Service API.

## Input Contract
- machine (string, required)
- service (string, required)
- action (enum: start|stop|restart|status, required)

## Output Contract
- service_state (enum: running|stopped|failed|unknown)
- logs_tail (string, optional)

## Validation Rules
- service must appear in the allowed-services list for that machine/role (permission_guard)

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
- Integrates with: remote_shell, permission_guard
- Config keys: permissions.yaml (allowed_services)
- Implementation: scripts/remote_service_manager.py (systemd/Linux targets only)
