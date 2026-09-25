---
name: windows_event_log
category: local
agent: local_agent
protocol_version: 1.0
---

## Purpose
Read Windows event logs (System, Application, service logs such as Microsoft-Windows-PowerShell/Operational), filtered by level, time window, source and event ID. Read-only.

## Input Contract
- operation (enum: query|list_logs, required)
- log (string, optional, default System) - query: log name
- level (string or list, optional) - critical|error|warning|info|verbose
- since_hours (int, optional, default 24, 1-2160)
- provider (string, optional) - event source, e.g. Service Control Manager
- event_id (int or list of up to 20, optional)
- max_events (int, optional, default 50, max 500) - newest first
- message_chars (int, optional, default 1000, 50-8000) - longer messages are cut
- pattern (string, optional) - list_logs: log-name wildcard, default *

## Output Contract
- query: log, since_hours, events [{time (ISO 8601), id, level, provider, message}], truncated (true when max_events was reached)
- list_logs: logs [{log, records, last_write}] - only logs that have records, at most 500

## Validation Rules
- log/provider names: letters, digits, space . _ / ( ) - ; values reach PowerShell only as quoted literals
- no matching events is an empty list, not an error

## Retry Logic
- Read-only: retried on ERR_TIMEOUT.

## Side Effects
- None besides the runtime's audit entry and events.

## Error Codes
- ERR_INVALID_INPUT: unknown log, bad filter
- ERR_PERMISSION_DENIED: Windows refused (the Security log needs an elevated Toolshed)
- ERR_NOT_IMPLEMENTED: not running on Windows (use remote_monitor tail_log on Linux)

## Notes
- Implementation: scripts/windows_event_log.py via skills/_lib/windows_ps.py (Get-WinEvent -FilterHashtable)
- Pairs with examples/incident_response.md for this PC.
