---
name: remote_filesystem
category: remote
agent: remote_agent
protocol_version: 1.0
---

## Purpose
Remote file read/write/list/delete via SFTP with SSH fallback; respects remote sandbox.

## Input Contract
- machine (string, required)
- operation (enum: read|write|list|delete|stat, required)
- path (string, required)
- content (string, required for write)

## Output Contract
- status (enum: ok|error)
- data
- bytes_affected (int)

## Validation Rules
- same sandbox rule as filesystem_ops, scoped per machine
- reuses the remote_shell session pool for the target machine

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
- Config keys: remote.sandbox_roots
- Implementation: scripts/remote_filesystem.py (shells out to system scp/ssh)
