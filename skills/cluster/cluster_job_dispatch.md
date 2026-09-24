---
name: cluster_job_dispatch
category: cluster
agent: cluster_agent
protocol_version: 1.0
---

## Purpose
Submit a batch job, task, or container to the cluster scheduler.

## Input Contract
- cluster (string, required)
- job_spec (map, required; image/command/resources)

## Output Contract
- job_id (string)
- status (string)
- submitted_at (timestamp)

## Validation Rules
- resource_allocator.can_fit(job_spec) checked before submit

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
- Integrates with: cluster_health_monitor, state_registry, resource_allocator
- Config keys: cluster.scheduler_endpoint, cluster.default_namespace
- Implementation: scripts/cluster_job_dispatch.py (Kubernetes via kubectl apply; Nomad/Slurm not yet implemented)
