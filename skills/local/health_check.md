---
name: health_check
category: local
agent: local_agent
protocol_version: 1.0
---

## Purpose
System health and dependency verification. Checks Toolshed runtime, config, permissions, external tools, and connectivity. Use as a pre-flight check before running workflows or deploying.

## Input Contract
- operation (enum: check|doctor|validate_config|test_remote|test_hypervisor|test_cluster, required)
- fix (boolean, optional, default false) - for doctor: attempt to fix issues
- verbose (boolean, optional, default false) - include debug details

## Output Contract
- status (enum: healthy|degraded|unhealthy)
- checks [{name, status: ok|warn|fail, message, fix_hint?, level: required|optional}]
- summary (string)
- fixable (boolean) - whether fix=true would resolve issues

## Validation Rules
- operation must be one of: check, doctor, validate_config, test_remote, test_hypervisor, test_cluster

## Retry Logic
- Transient errors: up to 3 attempts for read-only operations
- Network checks: retry with backoff

## Side Effects
- Event emitted: skill.action_performed
- Audit entry: logged with timestamp, actor, outcome.

## Error Codes
- ERR_INVALID_INPUT: Input validation failed.
- ERR_PERMISSION_DENIED: ACL check failed.
- ERR_TIMEOUT: Operation exceeded timeout.
- ERR_NOT_IMPLEMENTED: Backend not available.

## Notes
- Integrates with: environment_capture, audit_logger, permission_guard
- Config keys: none
- Implementation: scripts/health_check.py