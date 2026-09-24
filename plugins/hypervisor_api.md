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
- Implemented (Phase 7): `plugins/hypervisor_api.py` - `from plugins import hypervisor_api`. Every function goes through
  `dispatch()`, so permissions, retries and audit apply; failures raise `plugins.ToolshedError`.
