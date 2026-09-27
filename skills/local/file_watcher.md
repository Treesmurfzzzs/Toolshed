---
name: file_watcher
category: local
agent: local_agent
protocol_version: 1.0
---

## Purpose
Watch files and directories for changes (create, modify, delete, rename) and emit events. Agents can subscribe to file changes for reactive workflows, auto-reload, or change detection.

## Input Contract
- operation (enum: watch|unwatch|list|events, required)
- path (string, required for watch, unwatch) - path to watch (must be in sandbox)
- recursive (boolean, optional, default true) - watch subdirectories
- events (array[string], optional, default ["modify", "create", "delete"]) - events to watch
- filter (string, optional) - glob pattern filter (e.g., "*.py", "*.md")
- debounce_ms (integer, optional, default 500) - debounce rapid changes
- watch_id (string, optional, for unwatch, events) - watch identifier from watch
- limit (integer, optional, default 100, max 1000) - for events: max events returned
- since (number, optional) - unix timestamp, return events after this time

## Output Contract
- watch_id (string, for watch) - unique identifier
- path (string)
- recursive (boolean)
- events (array[string])
- filter (string)
- watches (array[object], for list) - {watch_id, path, recursive, events, filter, created_at}
- events (array[object], for events) - {watch_id, path, event_type, timestamp, is_directory}

## Validation Rules
- path must be within sandbox roots
- events subset of: create, modify, delete, rename
- filter valid glob pattern
- debounce_ms 0-10000
- Max 50 concurrent watches

## Retry Logic
- Transient errors: up to 3 attempts for list, events
- watch/unwatch not retried

## Side Effects
- Event emitted: skill.action_performed
- Audit entry: logged
- Background watcher thread per watch (emits to agent_message_bus topic "file.changes")
- Events stored in state/stores/file_watcher/events.json (rolling 10000)

## Error Codes
- ERR_INVALID_INPUT: Invalid path, events, filter, watch_id
- ERR_PERMISSION_DENIED: ACL check failed, path outside sandbox
- ERR_TIMEOUT: Lock contention
- ERR_NOT_FOUND: Watch not found
- ERR_QUOTA_EXCEEDED: Max watches reached

## Notes
- Uses platform-native APIs: ReadDirectoryChangesW (Windows), inotify (Linux), kqueue (macOS)
- Falls back to polling (2s interval) if native not available
- Events published to agent_message_bus for real-time reactivity
- Integrates with: agent_workflow_coordinator (trigger on file change), agent_message_bus
- Designed for auto-reload, CI triggers, reactive agents