---
name: remote_monitor
category: remote
agent: remote_agent
protocol_version: 1.0
---

## Purpose
Tail remote logs, stream metrics, and watch remote processes.

## Input Contract
- machine (string, required)
- mode (enum: tail_log|metrics|watch_process, required)
- target (string, required; path or process name)
- interval_sec (int, optional)

## Output Contract
- stream_handle (for tail/watch modes)
- metrics_snapshot (for metrics mode)

## Validation Rules
- machine must be reachable
- target required and mode-appropriate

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
- Integrates with: cluster_health_monitor
- Config keys: remote.monitor_poll_interval_default
- Implementation: scripts/remote_monitor.py (one-shot snapshot via ssh, not a live stream)
