# remote_access plugin

## Wraps
remote_agent

## Functions
- exec, read, write, service (start/stop/restart/status), metrics

## Behavior
- Input validation before agent call
- Error translation to human-readable output
- Retries delegated to the wrapped agent

## Notes
- Implemented (Phase 7): `plugins/remote_access.py` - `from plugins import remote_access`. Every function goes through
  `dispatch()`, so permissions, retries and audit apply; failures raise `plugins.ToolshedError`.
