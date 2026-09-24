# Agent Patterns

## The five agents

| Agent | Owns | Escalates to |
|---|---|---|
| local_agent | filesystem_ops, terminal_exec, process_manager, system_profile, session_dispatch, shared_store, app_packager | safety_agent |
| remote_agent | remote_shell, remote_filesystem, remote_monitor, remote_service_manager | hypervisor_agent |
| hypervisor_agent | hypervisor_manager, vm_lifecycle, vm_remote_access | cluster_agent |
| cluster_agent | cluster_node_discovery, cluster_job_dispatch, cluster_health_monitor, cluster_sync | safety_agent |
| safety_agent | permission_guard, audit_logger, sandbox_exec, restricted_exec | - |

Each `agents/<name>.md` holds that agent's decision tree (which intent maps to which skill) and its
failure-mode table. The runtime implements the flow they share.

## Shared decision flow

Every agent follows the same six steps, implemented once in `dispatch()`: validate, authorize, route,
execute with idempotent-only retries, record, return. See `ARCHITECTURE.md`. Agents never call each other
directly; a follow-up action is another `dispatch()` with its own permission check.

## Failure handling

- **Deny**: stop and report. Never retry, never try another skill to get the same effect. `_meta.escalated_to`
  is `safety_agent`.
- **Transient (`ERR_TIMEOUT`)**: retried 3 times with backoff, only for read-only calls.
- **Anything else except `ERR_INVALID_INPUT`**: `_meta.escalated_to` names the next agent up, as a pointer for
  the caller (a remote failure may be a VM problem, a VM failure a cluster problem). Nothing is re-run
  automatically.
- **Unavailable backend**: `ERR_NOT_IMPLEMENTED` says what is missing (Docker, virsh, kubectl, a non-kvm
  hypervisor type). It is never silently substituted with something weaker.

## State tracking

- `logs/state_registry.json` is write-through: a successful state change for a VM (`vm:<hv>/<name>`), process
  (`process:<pid>`), job (`job:<cluster>/<id>`) or background session (`session:<pid>`) is recorded before the
  result returns. Writes are locked and atomic.
- `logs/processes.json` is `process_manager`'s ownership table: only processes listed there can be stopped
  without `override`.
- `logs/events.jsonl` gets `dispatch.requested` / `dispatch.completed` for every call.

## Long-running and interactive work

`session_dispatch` decides between running inline and handing off to a real terminal window, based on the
estimated duration, interactivity, output volume or an explicit request. Builds (`app_packager`) and anything
you want to watch belong there (or in `plugins.terminal.stream`).

## Not implemented (by design, for now)

The orchestration specs in `orchestration/` (event loop, resource allocator, failure recovery) are designs.
Only the state registry and events exist, inside the runtime. There is no background daemon: nothing happens
unless something calls `dispatch()`.
