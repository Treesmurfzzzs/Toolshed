---
name: audit_logger
category: safety
agent: safety_agent
protocol_version: 1.0
---

## Purpose
Append-only audit trail; supports logging and querying by user/machine/time.

## Input Contract
- operation (enum: log|query, required)
- entry (map, required for log)
- filter (actor/machine/time_range map, required for query)

## Output Contract
- log_id (string, for log)
- entries[] (for query)

## Validation Rules
- log entries are append-only; no update or delete path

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
- Integrates with: permission_guard, referenced by every skill
- Config keys: audit_policy.yaml
- Implementation: scripts/audit_logger.py (append-only JSONL at logs/audit.log.jsonl)
