---
name: shared_store
category: local
agent: local_agent
protocol_version: 1.0
source: imported from 13th_State_Hierarchy/quaestors/tools.py (Store)
---

## Purpose
Namespaced key/value scratchpad that several Claude sessions, subagents or scheduled tasks on this machine can share safely, with every entry attributed to its writer.

## Input Contract
- operation (enum: put|get|list|drop, required)
- namespace (string, optional, default "default") - letters, digits, dot, dash, underscore
- key (string, required for put, get and drop)
- value (any, required for put) - any JSON value
- by (string, optional) - attribution; defaults to the dispatching actor

## Output Contract
- namespace (string)
- key, value, by, updated_at (get)
- entries [{key, by, updated_at}] (list)
- key, by, operation (put, drop)

## Validation Rules
- namespace and key are required where listed; namespace must match [A-Za-z0-9_.-]{1,64}
- readers never lock; writers take a lock and publish atomically, so no torn reads and no lost updates

## Retry Logic
- Transient errors: up to 3 attempts for get/list; put/drop return ERR_TIMEOUT on lock contention without changing anything.
- Permanent errors: fail immediately with reason.

## Side Effects
- Event emitted: `skill.action_performed`
- Audit entry: logged with timestamp, user, outcome.
- Writes state/stores/<namespace>.json

## Error Codes
- `ERR_INVALID_INPUT`: Input validation failed or key not found.
- `ERR_PERMISSION_DENIED`: ACL check failed.
- `ERR_TIMEOUT`: lock contention; nothing was changed.

## Notes
- Integrates with: session_dispatch, process_manager (coordinate background work), cluster_sync (cluster-wide equivalent)
- Config keys: none
- Implementation: scripts/shared_store.py
