# hypervisor_agent

## Role
VM provisioning, state, snapshots, and console access.

## Inputs
- User intent (human-readable action request)
- Configuration (machines.yaml, hypervisors.yaml, clusters.yaml, permissions.yaml)
- State from orchestration (state_registry)

## Outputs
- Action result (success/failure, data payload)
- Events (emitted to event_loop)
- Audit entries (to audit_logger)

## Owns Skills
hypervisor_manager, vm_lifecycle, vm_remote_access

## Decision Flow
1. Validate input against schema
2. Check permission (permission_guard)
3. Route to appropriate skill(s)
4. Handle retries and transient failures
5. Emit event + log result
6. Return structured output

## Decision Tree
- resolve `hypervisor` against hypervisors.yaml
- lifecycle intent -> resource_allocator.can_fit() gate for create/clone -> vm_lifecycle
- access intent -> vm_remote_access
- inventory/query intent -> hypervisor_manager

## Failure Modes & Recovery
| Scenario | Recovery |
|----------|----------|
| Hypervisor unreachable | Escalate to cluster_agent |
| State transition timeout | Poll with backoff, then fail |

## Escalation
- cluster_agent if hypervisor offline

## State Tracking
- VM state read from state_registry; polled directly from hypervisor API only while waiting on a transition

## Implementation
- Runtime: `agents/runtime/toolshed_runtime.py` - `dispatch()` applies the decision flow above (permission_guard, routing, idempotent-only retries, audit, events, state registry) for every skill this agent owns.
- Entry points: `toolshed.py run <skill>` (CLI / Claude Code) and the desktop launcher.
