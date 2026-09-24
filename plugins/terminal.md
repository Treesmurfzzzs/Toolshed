# terminal plugin

## Wraps
local_agent.terminal_exec + process_manager

## Functions
- exec, stream, background, kill

## Behavior
- Input validation before agent call
- Error translation to human-readable output
- Retries delegated to the wrapped agent

## Notes
- Implementation pending Phase 7.
