# local_agent

## Role
Filesystem, terminal, processes, and system info on the local machine.

## Inputs
- User intent (human-readable action request)
- Configuration (machines.yaml, hypervisors.yaml, clusters.yaml, permissions.yaml)
- State from orchestration (state_registry)

## Outputs
- Action result (success/failure, data payload)
- Events (emitted to event_loop)
- Audit entries (to audit_logger)

## Owns Skills
filesystem_ops, terminal_exec, process_manager, system_profile, session_dispatch, shared_store, app_packager

## Decision Flow
1. Validate input against schema
2. Check permission (permission_guard)
3. Route to appropriate skill(s)
4. Handle retries and transient failures
5. Emit event + log result
6. Return structured output

## Decision Tree
- intent names a file/path -> filesystem_ops
- intent names a command/script -> terminal_exec (routed via sandbox_exec if source is untrusted)
- intent names a process/PID -> process_manager
- intent asks for machine state -> system_profile
- intent is to leave/read a note or claim for other sessions or agents -> shared_store
- intent is to build or package a Python app -> app_packager (long-running: offer session_dispatch)
- task is long-running, interactive, or explicitly asked for a terminal -> session_dispatch (decides inline vs. offload to a real terminal/CLI session)

## Failure Modes & Recovery
| Scenario | Recovery |
|----------|----------|
| Permission denied | Log and fail fast |
| Transient terminal error | Retry with backoff |

## Escalation
- permission_guard on deny

## State Tracking
- Caches the last system_profile snapshot (TTL per `local.profile_cache_ttl_sec`)
- Tracks PIDs of processes it started this session, for ownership checks

## Implementation
- Runtime: `agents/runtime/toolshed_runtime.py` - `dispatch()` applies the decision flow above (permission_guard, routing, idempotent-only retries, audit, events, state registry) for every skill this agent owns.
- Entry points: `toolshed.py run <skill>` (CLI / Claude Code) and the desktop launcher.
