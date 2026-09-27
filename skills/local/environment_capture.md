---
name: environment_capture
category: local
agent: local_agent
protocol_version: 1.0
---

## Purpose
Capture and restore complete environment state: environment variables, working directory, open files, running processes, network connections, and tool versions. Enables checkpoint/restore for agent sessions and reproducibility.

## Input Contract
- operation (enum: capture|restore|diff|list|export|import, required)
- snapshot_id (string, optional) - specific snapshot (latest if omitted)
- name (string, optional, for capture) - human-readable name
- include (array[string], optional, default ["env", "cwd", "processes", "network", "tools"]) - what to capture
- filter (object, optional) - filter: {env_prefix?, process_name?, port?}
- format (enum: json|yaml|shell, optional, default json) - for export
- path (string, optional, for export/import) - file path (in sandbox)

## Output Contract
- snapshot_id (string, for capture) - unique identifier
- name (string)
- created_at (number)
- captured (object) - {env, cwd, processes, network, tools, ...}
- snapshots (array[object], for list) - {snapshot_id, name, created_at, size}
- diff (object, for diff) - {added, removed, changed} per category
- export_path (string, for export)

## Validation Rules
- include items subset of: env, cwd, processes, network, tools, python_packages, node_packages
- filter keys: env_prefix, process_name, port
- snapshot_id format: [a-z][a-z0-9._-]{0,63}
- path must be in sandbox
- Max 100 snapshots

## Retry Logic
- Transient errors: up to 3 attempts (read-only)
- capture/restore not retried

## Side Effects
- Event emitted: skill.action_performed
- Audit entry: logged
- Writes state/stores/environment_capture/<snapshot_id>.json
- Captures: env vars (filtered), cwd, process list (pid, name, cmd, cpu%), network (listening ports), tool versions (python, node, git, docker, etc.)

## Error Codes
- ERR_INVALID_INPUT: Invalid include, filter, snapshot_id, path
- ERR_PERMISSION_DENIED: ACL check failed
- ERR_TIMEOUT: Lock contention, process enumeration timeout
- ERR_NOT_FOUND: Snapshot not found
- ERR_QUOTA_EXCEEDED: Max snapshots reached

## Notes
- Integrates with: agent_session_registry (correlate with agent), remote_context_sync (sync env)
- Redacts sensitive env vars (keys, tokens, passwords) by default
- Restore applies env vars, cd, but cannot restart processes
- Diff shows what changed between snapshots
- Export/import for portability across machines
- Designed for session checkpointing, debugging, reproducibility