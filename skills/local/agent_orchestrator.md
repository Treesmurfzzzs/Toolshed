---
name: agent_orchestrator
category: local
agent: local_agent
protocol_version: 1.0
---

## Purpose
Orchestrate multiple AI agents with distinct personas, shared context, and tool access. Agents can be spawned for specific tasks, communicate via message bus, and share context through a CRDT-based pool. Enables collaborative problem-solving across specialized agents.

## Input Contract
- operation (enum: spawn_agent|run_task|get_status|share_context|terminate_agent|list_agents|get_agent_context|update_agent_context, required)
- agent_id (string, optional) - auto-generated if not provided for spawn
- persona (string, required for spawn_agent) - researcher|coder|critic|synthesizer|planner|custom
- custom_prompt (string, optional) - system prompt for custom persona
- tools (array[string], optional) - Toolshed skill names the agent can use
- task (object, required for run_task) - {description, input_data?, expected_output?, timeout_sec?}
- context (object, optional) - initial context for agent
- shared (boolean, optional, default false) - whether to share context with pool
- context_data (object, optional, for share_context/update_agent_context) - context to add/update
- target_agent_id (string, optional, for share_context) - specific agent or "all"

## Output Contract
- agent_id, persona, status, created_at, tools, context_keys (spawn_agent)
- agent_id, task_id, status, result, started_at, completed_at, tokens_used, cost_usd (run_task)
- agent_id, persona, status, context_keys, tokens_used, cost_usd, last_active (get_status)
- agent_id, context_data, updated_at (share_context, update_agent_context)
- agent_id (terminate_agent)
- agents [{agent_id, persona, status, tools, context_keys, created_at, last_active}] (list_agents)
- agent_id, context (get_agent_context)

## Validation Rules
- persona must be valid enum or custom with custom_prompt
- tools must be valid skill names from registry
- agent_id must match existing agent for get_status, terminate, etc.
- task.description required for run_task
- max 5 concurrent agents (configurable)

## Retry Logic
- Transient errors: up to 3 attempts for skill calls within task
- Agent task: not retried (idempotency handled by agent)
- Network errors to model gateway: retry with fallback

## Side Effects
- Event emitted: `skill.action_performed`
- Audit entry: logged with timestamp, actor, agent_id, tokens, cost
- Spawns agent in state/stores/agent_orchestrator/agents/{agent_id}.json
- Publishes agent events to agent_message_bus topic "agent.{agent_id}.events"
- Updates shared context pool (CRDT)

## Error Codes
- ERR_INVALID_INPUT: Invalid persona, tools, task format
- ERR_PERMISSION_DENIED: ACL check failed, tool not allowed
- ERR_TIMEOUT: Task exceeded timeout
- ERR_NOT_FOUND: Agent not found
- ERR_QUOTA_EXCEEDED: Max concurrent agents reached
- ERR_PROVIDER_ERROR: Model gateway error

## Notes
- Integrates with: model_gateway (LLM calls), source_manager (grounding), agent_message_bus (events), agent_session_registry (registration)
- Agents register in agent_session_registry on spawn
- Shared context uses CRDT for conflict-free concurrent updates
- Cost tracking via model_gateway usage
- Agents can be paused/resumed via context save/restore