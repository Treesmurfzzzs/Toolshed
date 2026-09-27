---
name: remote_context_sync
category: remote
agent: remote_agent
protocol_version: 1.0
---

## Purpose
Synchronize agent context, state, and knowledge across machines via SSH. Enables seamless agent migration and multi-machine collaboration by pushing/pulling context bundles.

## Input Contract
- operation (enum: push|pull|status|list_bundles, required)
- machine (string, required) - target machine from machines.yaml
- bundle_name (string, optional) - specific bundle to sync (default: auto)
- direction (enum: upload|download|bidirectional, optional, default bidirectional)
- include (array[string], optional) - what to sync: knowledge|sessions|workflows|tokens|all
- filter (object, optional) - filter by namespace, agent_id, workflow_id
- compress (boolean, optional, default true) - compress before transfer

## Output Contract
- bundle_name (string)
- machine (string)
- direction (string)
- synced_items (array[string]) - what was transferred
- bytes_transferred (integer)
- duration_ms (integer)
- bundles (array[object], for list_bundles) - {name, created_at, size, items}
- status (object, for status) - {last_sync, pending_changes, conflicts}

## Validation Rules
- machine must exist in machines.yaml
- bundle_name format: [a-z][a-z0-9._-]{0,63}
- include items must be valid
- filter keys: namespace, agent_id, workflow_id

## Retry Logic
- Transient errors: up to 3 attempts with backoff (network)
- Push/pull not retried on conflict (manual resolution)

## Side Effects
- Event emitted: skill.action_performed
- Audit entry: logged
- Uses remote_filesystem for transfer
- Creates bundle archives in state/stores/remote_context_sync/
- Publishes sync events to agent_message_bus topic "context.sync"

## Error Codes
- ERR_INVALID_INPUT: Invalid machine, bundle, filter
- ERR_PERMISSION_DENIED: ACL check failed (remote skills)
- ERR_TIMEOUT: SSH transfer timeout
- ERR_NOT_FOUND: Machine, bundle not found
- ERR_CONFLICT: Concurrent modifications detected

## Notes
- Requires SSH key access to target machine
- Bundles are tar.gz archives with manifest.json
- Conflict resolution: last-write-wins with manifest timestamps
- Integrates with: agent_knowledge_share, agent_session_registry, agent_workflow_coordinator, token_budget_manager
- Use for agent migration, backup, multi-machine workflows