---
name: model_gateway
category: local
agent: local_agent
protocol_version: 1.0
---

## Purpose
Unified gateway for LLM providers (OpenAI, Anthropic, Google, Cohere, Ollama, llama.cpp). Routes requests based on task type, handles streaming, cost tracking, rate limiting, and fallbacks. Single interface for all agent LLM calls.

## Input Contract
- operation (enum: chat|complete|embed|list_models|estimate_cost|stream, required)
- messages (array[object], required for chat) - [{role: user|assistant|system|tool, content: string, tool_calls?, tool_call_id?}]
- prompt (string, required for complete) - prompt text
- model (string, optional) - specific model override
- task_type (enum: reasoning|coding|creative|fast|local|embedding, optional) - routes to best model per config
- temperature (number, optional, default 0.7) - 0.0 to 2.0
- max_tokens (integer, optional) - max output tokens
- tools (array[object], optional) - OpenAI function calling format
- tool_choice (string|object, optional) - auto|none|required|{function: name}
- stream (boolean, optional, default false) - return SSE stream
- provider (string, optional) - force specific provider: openai|anthropic|google|cohere|ollama|llamacpp

## Output Contract
- response (object, for chat/complete) - {id, model, choices: [{message: {role, content, tool_calls?}, finish_reason}], usage: {prompt_tokens, completion_tokens, total_tokens}}
- embeddings (array[array[number]], for embed) - list of embedding vectors
- models (array[object], for list_models) - [{provider, model_id, capabilities, context_window, pricing}]
- estimated_cost (number, for estimate_cost) - estimated cost in USD
- stream (generator, for stream) - yields {delta: {content?, tool_calls?}, finish_reason?}

## Validation Rules
- messages required for chat, prompt required for complete
- temperature between 0.0 and 2.0
- max_tokens positive if provided
- tools must be valid OpenAI function schema
- model must be available from provider if specified
- task_type must be valid enum

## Retry Logic
- Transient errors: up to 3 attempts with exponential backoff for network calls
- Rate limit errors: wait for reset + retry
- Provider errors: try fallback provider if configured

## Side Effects
- Event emitted: `skill.action_performed`
- Audit entry: logged with timestamp, actor, model, tokens, cost
- Cost tracking in state/stores/model_gateway/usage.json

## Error Codes
- ERR_INVALID_INPUT: Invalid messages, prompt, parameters
- ERR_PERMISSION_DENIED: ACL check failed
- ERR_TIMEOUT: Request timeout
- ERR_NOT_IMPLEMENTED: Provider not available, model not supported
- ERR_RATE_LIMITED: Rate limit exceeded, retry after
- ERR_PROVIDER_ERROR: Provider returned error

## Notes
- Integrates with: agent_orchestrator (LLM calls), source_manager (embeddings), studio_producer (generation)
- Config keys: model_gateway.default_provider, providers.*, routing.*, cost_tracking.enabled
- Providers: OpenAI, Anthropic, Google (Gemini), Cohere, Mistral, Ollama, llama.cpp
- Routing: task_type maps to best model per config (reasoning→o1, coding→Claude-3.5-sonnet, etc.)
- Cost tracking: tracks input/output tokens per model, estimates cost
- Streaming: SSE format compatible with OpenAI
- Fallbacks: automatic fallback chain per task_type