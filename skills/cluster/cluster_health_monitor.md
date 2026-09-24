---
name: cluster_health_monitor
category: cluster
agent: cluster_agent
protocol_version: 1.0
---

## Purpose
Poll cluster state, node health, and job progress; raises alerts.

## Input Contract
- cluster (string, required)
- scope (enum: nodes|jobs|all, optional, default all)

## Output Contract
- cluster_snapshot {node_health[], job_status[]}
- alerts[]

## Validation Rules
- cluster must exist in clusters.yaml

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
- Integrates with: cluster_node_discovery, audit_logger
- Config keys: cluster.health_poll_interval, cluster.alert_thresholds
- Implementation: scripts/cluster_health_monitor.py (Kubernetes via kubectl)
