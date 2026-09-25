---
name: agent_session_registry
category: local
agent: local_agent
protocol_version: 1.0
---

## Purpose
Registry of the AI agent sessions (Claude Code, opencode, custom) active on this machine: who is up, what they can do and how busy they are. Agents register on startup, heartbeat while working and deregister on shutdown, so other agents and workflows can find them.

## Input Contract
- operation (enum: register|heartbeat|deregister|list|get|update_capabilities|update_status, required)
- agent_id (string, required except for list) - [a-z][a-z0-9._-]{0,63}, e.g. claude-code-tree, opencode-main
- agent_type (enum: claude_code|opencode|custom, required for register)
- capabilities (list, optional) - skill names, tools or domains; up to 50 non-empty strings
- metadata (map, optional) - free-form (version, workspace, project...); at most 16 KB as JSON
- status (enum: idle|busy|degraded|offline, required for update_status)
- ttl_sec (int, optional, default 300, clamped 60-3600) - register/heartbeat: expiry without a heartbeat
- filter (map, optional) - list: {agent_type?, status?, capability?}

## Output Contract
- register: agent_id, registered_at, expires_at, capabilities, metadata
- heartbeat / update_status / update_capabilities: agent_id, updated_at, expires_at, agent_status
- deregister: agent_id
- get: the session - agent_id, agent_type, agent_status, capabilities, metadata, registered_at, last_heartbeat, expires_at, ttl_sec, registered_by
- list: agents [same shape as get]
- A session's state is always `agent_status`; `status` is the result envelope.

## Validation Rules
- agent_id / agent_type / status / capabilities / metadata as above
- register refuses an agent_id that is live under a different agent_type; once it has expired it can be re-registered as anything
- at most 100 live agents
- update_* on an expired session is refused; a heartbeat revives it

## Retry Logic
- list and get are read-only and retried on ERR_TIMEOUT; register/heartbeat/deregister/update_* are not.

## Side Effects
- Writes state/stores/agent_session_registry/sessions.json (read-modify-write under one file lock)
- Publishes agent.online / agent.offline to the agent_message_bus topic `agent.lifecycle` (best effort)
- Audit entry and dispatch events via the runtime, like every skill

## Error Codes
- ERR_INVALID_INPUT: bad input, unknown/expired agent, type conflict, registry full
- ERR_PERMISSION_DENIED: the runtime's permission check refused the call
- ERR_TIMEOUT: the registry file stayed locked; nothing was changed

## Notes
- Expiry is lazy - there is no background reaper. A session past its TTL reads as `offline`; a day later it is purged on the next write.
- Heartbeat every ttl_sec/3 (e.g. every 100 s with the default 300 s).
- `registered_by` records the dispatching actor (TOOLSHED_ACTOR); a request can't set it.
- Used by agent_workflow_coordinator: agent steps can only start, and be claimed, while their agent is live here.
- Implementation: scripts/agent_session_registry.py, storage helpers in skills/_lib/agent_bus.py
