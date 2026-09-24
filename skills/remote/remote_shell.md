---
name: remote_shell
category: remote
agent: remote_agent
protocol_version: 1.0
---

## Purpose
SSH exec and interactive shell sessions; key or password auth; multiplexed per machine.

## Input Contract
- machine (string, required; key into machines.yaml)
- command (string, required unless interactive)
- interactive (bool, optional)
- timeout_sec (int, optional)

## Output Contract
- stdout (string)
- stderr (string)
- exit_code (int)
- session_id (string, for interactive mode)

## Validation Rules
- machine must exist in machines.yaml
- auth resolved from config only, never accepted inline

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
- Integrates with: remote_filesystem, permission_guard
- Config keys: machines.yaml, remote.max_sessions_per_machine
- Implementation: scripts/remote_shell.py (shells out to system ssh; interactive mode not supported, see session_dispatch)
