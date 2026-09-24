---
name: process_manager
category: local
agent: local_agent
protocol_version: 1.0
---

## Purpose
Start/stop/signal/monitor local processes and process trees; tracks PIDs and resource usage.

## Input Contract
- operation (enum: start|stop|signal|status|list, required)
- target (pid or command, required unless operation=list)
- signal (string, optional, default SIGTERM)

## Output Contract
- pid (int)
- state (enum: running|stopped|stopping|not_found)
- resource_usage (cpu_pct, mem_mb)

## Validation Rules
- stop/signal requires the process was launched by this agent, or an explicit override flag
- target required unless operation=list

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
- Integrates with: terminal_exec, system_profile
- Config keys: local.process_owner_check, local.max_tracked_processes
- Implementation: scripts/process_manager.py (zombie-aware liveness check; see script docstring)
