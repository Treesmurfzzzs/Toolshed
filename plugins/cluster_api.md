# cluster_api plugin

## Wraps
cluster_agent

## Functions
- nodes, submit, status, health, sync

## Behavior
- Input validation before agent call
- Error translation to human-readable output
- Retries delegated to the wrapped agent

## Notes
- Implemented (Phase 7): `plugins/cluster_api.py` - `from plugins import cluster_api`. Every function goes through
  `dispatch()`, so permissions, retries and audit apply; failures raise `plugins.ToolshedError`.
