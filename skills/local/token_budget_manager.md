---
name: token_budget_manager
category: local
agent: local_agent
protocol_version: 1.0
---

## Purpose
Track and manage token usage across agent sessions, skills, and workflows. Provides budgets, alerts, and automatic compaction triggers to prevent context window overflow.

## Input Contract
- operation (enum: set_budget|get_usage|record_usage|check_budget|reset|history, required)
- session_id (string, required) - unique session identifier
- budget_tokens (integer, optional, for set_budget) - max tokens for session
- warning_threshold (number, optional, default 0.8) - warn at fraction of budget (0.0-1.0)
- critical_threshold (number, optional, default 0.95) - critical at fraction
- tokens_used (integer, optional, for record_usage) - tokens to add
- skill_name (string, optional, for record_usage) - skill that consumed tokens
- metadata (object, optional) - additional context

## Output Contract
- session_id (string)
- budget_tokens (integer)
- tokens_used (integer)
- tokens_remaining (integer)
- usage_percent (number)
- status (enum: ok|warning|critical|exceeded)
- history (array[object], for history) - {timestamp, tokens, skill, metadata}
- alert (string, optional) - warning message if threshold crossed

## Validation Rules
- session_id format: [a-z][a-z0-9._-]{0,63}
- budget_tokens positive integer, max 1000000
- thresholds between 0.0 and 1.0
- warning_threshold < critical_threshold
- tokens_used non-negative
- Max 1000 history entries per session

## Retry Logic
- Transient errors: up to 3 attempts (read-only)
- Write operations not retried

## Side Effects
- Event emitted: skill.action_performed
- Audit entry: logged
- Writes state/stores/token_budget/<session_id>.json
- Publishes budget alerts to agent_message_bus topic "token_budget.alerts"

## Error Codes
- ERR_INVALID_INPUT: Invalid arguments, session_id format, threshold values
- ERR_PERMISSION_DENIED: ACL check failed
- ERR_TIMEOUT: Lock contention
- ERR_QUOTA_EXCEEDED: History limit reached

## Notes
- Integrates with: agent_message_bus (alerts), agent_session_registry (session correlation)
- Agents should call record_usage after each LLM interaction
- Automatic compaction suggestion when critical
- Budget persists across agent restarts
- Designed for multi-agent token governance