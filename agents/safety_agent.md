# safety_agent

## Role
Permission enforcement, audit trail, sandboxing, and failure recovery.

## Inputs
- User intent (human-readable action request)
- Configuration (machines.yaml, hypervisors.yaml, clusters.yaml, permissions.yaml)
- State from orchestration (state_registry)

## Outputs
- Action result (success/failure, data payload)
- Events (emitted to event_loop)
- Audit entries (to audit_logger)

## Owns Skills
permission_guard, audit_logger, sandbox_exec, restricted_exec

## Decision Flow
1. Validate input against schema
2. Check permission (permission_guard)
3. Route to appropriate skill(s)
4. Handle retries and transient failures
5. Emit event + log result
6. Return structured output

## Decision Tree
- every inbound action from any agent -> permission_guard.check() first, always
- deny -> audit_logger.log(deny) -> return denial, no further routing
- allow but source untrusted -> sandbox_exec when Docker is reachable, otherwise restricted_exec (allowlisted argv, no shell); never an unsandboxed shell
- audit_logger flags a policy-violation pattern -> halt actor, escalate to user

## Failure Modes & Recovery
| Scenario | Recovery |
|----------|----------|
| Uncertain action legality | Default DENY |
| Policy violation detected | Trigger incident response |

## Escalation
- none - default-deny terminus

## State Tracking
- Holds the live permission matrix (permissions.yaml) in memory; audit log itself is append-only and external

## Implementation
- Runtime: `agents/runtime/toolshed_runtime.py` - `dispatch()` applies the decision flow above (permission_guard, routing, idempotent-only retries, audit, events, state registry) for every skill this agent owns.
- Entry points: `toolshed.py run <skill>` (CLI / Claude Code) and the desktop launcher.
