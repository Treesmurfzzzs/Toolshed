# remote_agent

## Role
SSH access, remote files, remote processes, and remote services.

## Inputs
- User intent (human-readable action request)
- Configuration (machines.yaml, hypervisors.yaml, clusters.yaml, permissions.yaml)
- State from orchestration (state_registry)

## Outputs
- Action result (success/failure, data payload)
- Events (emitted to event_loop)
- Audit entries (to audit_logger)

## Owns Skills
remote_shell, remote_filesystem, remote_monitor, remote_service_manager

## Decision Flow
1. Validate input against schema
2. Check permission (permission_guard)
3. Route to appropriate skill(s)
4. Handle retries and transient failures
5. Emit event + log result
6. Return structured output

## Decision Tree
- resolve `machine` against machines.yaml; not found -> ask hypervisor_agent if it's a known VM name
- exec/file/service intent -> route to the matching skill
- SSH failure -> retry w/ backoff -> still failing -> check hypervisor_agent for VM state before giving up

## Failure Modes & Recovery
| Scenario | Recovery |
|----------|----------|
| Network timeout | Retry 3x exponential backoff; escalate after max retries |
| Host is a managed VM | Escalate to hypervisor_agent |

## Escalation
- hypervisor_agent if target is a managed VM

## State Tracking
- One multiplexed SSH session per machine, keyed by session_id
- Session invalidated on machine config change or explicit close

## Implementation
- Runtime: `agents/runtime/toolshed_runtime.py` - `dispatch()` applies the decision flow above (permission_guard, routing, idempotent-only retries, audit, events, state registry) for every skill this agent owns.
- Entry points: `toolshed.py run <skill>` (CLI / Claude Code) and the desktop launcher.
