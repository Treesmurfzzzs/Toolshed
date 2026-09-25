---
name: windows_service_manager
category: local
agent: local_agent
protocol_version: 1.0
---

## Purpose
List and inspect Windows services on this PC, and start, stop or restart the ones you have allowlisted.

## Input Contract
- operation (enum: list|status|start|stop|restart, required)
- name (string, required except for list) - the exact service name (e.g. Spooler, W32Time), no wildcards
- pattern (string, optional) - list: name wildcard, default *
- state (enum: Running|Stopped|Paused|StartPending|StopPending, optional) - list filter

## Output Contract
- list: services [{name, display_name, state, start_type}]
- status / start / stop / restart: service {name, display_name, state, start_type}, action

## Validation Rules
- start/stop/restart only for services named in `local.service_control_allowlist` (config/local.yaml, case-insensitive, empty by default)
- names are passed to PowerShell as quoted literals; exact names can't contain wildcard or control characters

## Retry Logic
- list and status are read-only and retried on ERR_TIMEOUT; start/stop/restart are not.

## Side Effects
- start/stop/restart change the service's state (Start-/Stop-/Restart-Service, never -Force, so a service with running dependents is not stopped)
- Audit entry and events via the runtime

## Error Codes
- ERR_INVALID_INPUT: unknown service or bad input
- ERR_PERMISSION_DENIED: not allowlisted, or Windows refused (most services need an elevated Toolshed)
- ERR_NOT_IMPLEMENTED: not running on Windows (use remote_service_manager for systemd)

## Notes
- Implementation: scripts/windows_service_manager.py via skills/_lib/windows_ps.py (PowerShell with -EncodedCommand)
- Config keys: local.service_control_allowlist
