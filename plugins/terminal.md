# terminal plugin

## Wraps
local_agent.terminal_exec + process_manager

## Functions
- exec, stream, background, status, kill

## Behavior
- Input validation before agent call
- Error translation to human-readable output
- Retries delegated to the wrapped agent

## Notes
- Implemented (Phase 7): `plugins/terminal.py` - `from plugins import terminal`. Every function goes through
  `dispatch()`, so permissions, retries and audit apply; failures raise `plugins.ToolshedError`.
