# hypervisor_api plugin

## Wraps
hypervisor_agent

## Functions
- list, power (start/stop/reboot), clone, snapshot, console_url

## Behavior
- Input validation before agent call
- Error translation to human-readable output
- Retries delegated to the wrapped agent

## Notes
- Implementation pending Phase 7.
