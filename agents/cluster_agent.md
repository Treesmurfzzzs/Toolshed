# cluster_agent

## Role
Node discovery, job dispatch, cluster health, and cross-node sync.

## Inputs
- User intent (human-readable action request)
- Configuration (machines.yaml, hypervisors.yaml, clusters.yaml, permissions.yaml)
- State from orchestration (state_registry)

## Outputs
- Action result (success/failure, data payload)
- Events (emitted to event_loop)
- Audit entries (to audit_logger)

## Owns Skills
cluster_node_discovery, cluster_job_dispatch, cluster_health_monitor, cluster_sync

## Decision Flow
1. Validate input against schema
2. Check permission (permission_guard)
3. Route to appropriate skill(s)
4. Handle retries and transient failures
5. Emit event + log result
6. Return structured output

## Decision Tree
- discovery intent -> cluster_node_discovery
- job intent -> resource_allocator.can_fit() gate -> cluster_job_dispatch
- health/status intent -> cluster_health_monitor
- config/state propagation intent -> cluster_sync

## Failure Modes & Recovery
| Scenario | Recovery |
|----------|----------|
| Node unreachable | Degrade gracefully, report stale cache |
| Quorum loss | Escalate to safety_agent |

## Escalation
- safety_agent on quorum loss

## State Tracking
- Node list cached with TTL; health snapshot refreshed on demand or by `cluster.health_poll_interval`

## Implementation
- Runtime: `agents/runtime/toolshed_runtime.py` - `dispatch()` applies the decision flow above (permission_guard, routing, idempotent-only retries, audit, events, state registry) for every skill this agent owns.
- Entry points: `toolshed.py run <skill>` (CLI / Claude Code) and the desktop launcher.
