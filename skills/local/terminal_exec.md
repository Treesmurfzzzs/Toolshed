---
name: terminal_exec
category: local
agent: local_agent
protocol_version: 1.0
---

## Purpose
Execute shell commands (bash/zsh/PowerShell); returns stdout/stderr/exit code; supports streaming.

## Input Contract
- command (string, required)
- cwd (string, optional)
- timeout_sec (int, optional, default 30)
- env (map, optional)

## Output Contract
- stdout (string)
- stderr (string)
- exit_code (int)
- duration_ms (int)

## Validation Rules
- command checked against `local.denylist_patterns` via permission_guard
- timeout_sec <= `local.max_exec_timeout`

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
- Integrates with: process_manager, sandbox_exec, permission_guard
- Config keys: local.shell, local.max_exec_timeout, local.denylist_patterns
- Implementation: scripts/terminal_exec.py
