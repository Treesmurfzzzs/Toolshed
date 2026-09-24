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
- Implementation pending Phase 7.
