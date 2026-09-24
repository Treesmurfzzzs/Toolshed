# filesystem plugin

## Wraps
local_agent.filesystem_ops

## Functions
- read, write, list, delete, stat

## Behavior
- Input validation before agent call
- Error translation to human-readable output
- Retries delegated to the wrapped agent

## Notes
- Implemented (Phase 7): `plugins/filesystem.py` - `from plugins import filesystem`. Every function goes through
  `dispatch()`, so permissions, retries and audit apply; failures raise `plugins.ToolshedError`.
