---
name: context_summarizer
category: local
agent: local_agent
protocol_version: 1.0
---

## Purpose
Summarize long conversation histories, logs, or text content into concise summaries preserving key decisions, facts, and action items. Agents can plug this into their workflow to manage context bloat by periodically summarizing old interactions.

## Input Contract
- operation (enum: summarize|summarize_file|summarize_messages, required)
- content (string, optional) - text to summarize (for summarize)
- path (string, optional) - file path to summarize (for summarize_file, must be in sandbox)
- messages (array[object], optional) - array of {role, content, timestamp} (for summarize_messages)
- max_length (integer, optional, default 500) - max summary length in characters
- focus (string, optional) - focus area: decisions|facts|actions|all
- style (enum: bullet|paragraph|structured, optional, default bullet)
- preserve_entities (boolean, optional, default true) - keep names, paths, IDs

## Output Contract
- summary (string) - the generated summary
- original_length (integer) - original content length
- summary_length (integer) - summary length
- compression_ratio (number) - summary_length / original_length
- key_points (array[string]) - extracted key points
- entities (array[string]) - preserved entities (names, paths, IDs)

## Validation Rules
- content or path or messages required (one of)
- max_length between 100 and 5000
- focus must be one of: decisions, facts, actions, all
- path must be within sandbox roots
- messages array max 1000 items

## Retry Logic
- Transient errors: up to 3 attempts (read-only)
- Permanent errors: fail immediately

## Side Effects
- Event emitted: skill.action_performed
- Audit entry: logged with timestamp, actor, outcome
- No persistent storage (stateless)

## Error Codes
- ERR_INVALID_INPUT: Invalid arguments, content too large, path outside sandbox
- ERR_PERMISSION_DENIED: ACL check failed
- ERR_TIMEOUT: Operation exceeded timeout

## Notes
- Stdlib only: uses simple extractive summarization (frequency + position scoring)
- For ML-based summarization, agents should use external APIs
- Integrates with: agent_knowledge_share (store summaries), shared_store (cache)
- Designed for periodic context compaction in long-running agent sessions