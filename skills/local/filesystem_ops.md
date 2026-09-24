---
name: filesystem_ops
category: local
agent: local_agent
protocol_version: 1.0
---

## Purpose
Read/write/list/delete/stat local files and directories, sandbox path validated.

## Input Contract
- operation (enum: read|write|list|delete|stat, required)
- path (string, required)
- content (string, required for write)
- recursive (bool, optional, default false)

## Output Contract
- status (enum: ok|error)
- data (file content | listing | stat object)
- bytes_affected (int)

## Validation Rules
- path must resolve inside a configured `local.sandbox_roots` entry
- delete of non-empty dir requires recursive=true
- write requires parent dir to exist (no implicit mkdir)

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
- Integrates with: terminal_exec, permission_guard
- Config keys: local.sandbox_roots, local.max_file_size_mb
