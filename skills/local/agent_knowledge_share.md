---
name: agent_knowledge_share
category: local
agent: local_agent
protocol_version: 1.0
---

## Purpose
Shared knowledge base for AI agents to store, discover, and retrieve insights, patterns, decisions, and context. Agents can contribute findings (e.g., "root cause of bug X", "best practice for Y", "file Z maps to feature A"), tag them, and query by topic, tags, or semantic similarity. Enables cumulative learning across sessions and agents (Claude Code, Opencode, custom).

## Input Contract
- operation (enum: put|get|search|list|drop|tag|untag, required)
- namespace (string, optional, default "knowledge") - logical partition, format: [a-z][a-z0-9._:-]{0,31} (colon allowed)
- key (string, required for put, get, drop, tag, untag) - unique identifier, format: [a-z][a-z0-9._-]{0,63}
- value (object, required for put) - knowledge entry:
    - content (string, required) - markdown/text content
    - summary (string, optional) - one-line summary for listings
    - tags (array[string], optional) - searchable tags
    - source_agent (string, optional) - contributing agent_id
    - confidence (number, optional, default 1.0) - 0.0 to 1.0
    - references (array[string], optional) - file paths, URLs, skill names, workflow_ids
    - expires_at (number, optional) - unix timestamp for auto-expiry
- query (string, optional, for search) - full-text search query
- tags (array[string], optional, for search) - filter by tags (AND logic)
- namespace (string, optional, for search) - search specific namespace or all
- limit (integer, optional, default 20, max 100) - for search, list
- offset (integer, optional, default 0) - for search, list
- sort_by (enum: relevance|updated_at|created_at|confidence, optional, default relevance) - for search

## Output Contract
- namespace, key, created_at, updated_at, version (put)
- namespace, key, value, created_at, updated_at, version, tags (get)
- namespace, key, dropped_at (drop)
- entries [{namespace, key, summary, tags, source_agent, confidence, created_at, updated_at, version}] (list)
- results [{namespace, key, value, score, tags, source_agent, confidence, created_at, updated_at}] (search)
- namespace, key, tags (tag, untag)

## Validation Rules
- namespace must match ^[a-z][a-z0-9._-]{0,31}$
- key must match ^[a-z][a-z0-9._-]{0,63}$
- content max 64 KB; summary max 500 chars
- tags max 20 per entry, each tag max 32 chars, format: [a-z][a-z0-9_-]{0,31}
- confidence clamped to [0.0, 1.0]
- references max 50 items, each max 256 chars
- Maximum 1000 entries per namespace
- Entries versioned on put (optimistic locking via version field)
- Expired entries purged on access and by background cleaner

## Retry Logic
- Transient errors: up to 3 attempts for get, search, list (read-only)
- put/drop/tag/untag are not retried; return ERR_TIMEOUT on lock contention

## Side Effects
- Event emitted: `skill.action_performed` with {operation, namespace, key, tags?}
- Audit entry: logged with timestamp, actor, operation, namespace, key, outcome
- Writes state/stores/agent_knowledge_share/<namespace>.json
- On put: publishes "knowledge.new" to agent_message_bus topic "knowledge.<namespace>"
- Full-text index rebuilt incrementally (simple tokenization, no external deps)

## Error Codes
- ERR_INVALID_INPUT: Invalid namespace, key, content too large, bad tags, confidence out of range
- ERR_PERMISSION_DENIED: ACL check failed (namespace-level permissions in config/permissions.yaml)
- ERR_TIMEOUT: Lock contention on knowledge store
- ERR_NOT_FOUND: Entry not found (get, drop, tag, untag)
- ERR_CONFLICT: Version mismatch on put (optimistic lock)
- ERR_QUOTA_EXCEEDED: Namespace entry limit, content size, tag count

## Notes
- Integrates with: agent_message_bus (notifications), agent_session_registry (source_agent validation), shared_store (same storage pattern), audit_logger
- Config keys: knowledge_share.max_entries_per_namespace, knowledge_share.max_content_size, knowledge_share.index_rebuild_interval_sec, knowledge_share.default_namespace
- Attribution: uses TOOLSHED_ACTOR or dispatching actor as source_agent if not provided
- Search: simple BM25-like scoring on tokenized content + tags + summary; no ML embeddings (stdlib only)
- Tags enable structured categorization: "bug-fix", "pattern", "decision", "reference", "gotcha", "performance"
- Namespaces enable isolation: "project:toolshed", "project:myapp", "global", "team:backend"
- Designed for human-readable knowledge; not a vector database
- Agents should tag contributions for discoverability
- Confidence allows weighing conflicting advice (e.g., two agents suggest different fixes)