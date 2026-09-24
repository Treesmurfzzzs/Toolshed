---
name: cluster_sync
category: cluster
agent: cluster_agent
protocol_version: 1.0
---

## Purpose
Broadcast configuration and reconcile state across cluster nodes.

## Input Contract
- cluster (string, required)
- config_key (string, required)
- value (any, required)
- strategy (enum: broadcast|crdt|consensus, optional)

## Output Contract
- sync_status (string)
- version (int)

## Validation Rules
- value validated against config_key's schema
- concurrent conflicting writes resolved per configured strategy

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
- Integrates with: state_registry
- Config keys: cluster.sync_strategy_default
- Implementation: scripts/cluster_sync.py (Kubernetes ConfigMap; broadcast strategy only)
