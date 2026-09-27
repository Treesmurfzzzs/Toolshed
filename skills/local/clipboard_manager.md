---
name: clipboard_manager
category: local
agent: local_agent
protocol_version: 1.0
---

## Purpose
Cross-agent clipboard for sharing text, code snippets, file paths, and structured data between agents on the same machine. Persistent, namespaced, with history and search.

## Input Contract
- operation (enum: copy|paste|history|search|clear|list_namespaces, required)
- namespace (string, optional, default "default") - clipboard namespace
- key (string, optional, for copy, paste) - entry key (auto-generated if omitted)
- content (string, optional, for copy) - content to store
- content_type (enum: text|code|path|json|markdown, optional, default text)
- metadata (object, optional) - tags, source_agent, description
- query (string, optional, for search) - search query
- tags (array[string], optional, for search) - filter by tags
- limit (integer, optional, default 20, max 100) - for history, search
- offset (integer, optional, default 0)

## Output Contract
- key (string, for copy) - generated or provided key
- namespace (string)
- content (string, for paste)
- content_type (string)
- metadata (object)
- created_at (number)
- history (array[object], for history) - {key, content_preview, content_type, metadata, created_at}
- results (array[object], for search) - {key, content, content_type, metadata, score}
- namespaces (array[string], for list_namespaces)

## Validation Rules
- namespace format: [a-z][a-z0-9._-]{0,31}
- key format: [a-z][a-z0-9._-]{0,63} (auto-gen if omitted)
- content max 100KB
- content_type valid enum
- Max 1000 entries per namespace
- Metadata max 1KB

## Retry Logic
- Transient errors: up to 3 attempts (read-only)
- Write operations not retried

## Side Effects
- Event emitted: skill.action_performed
- Audit entry: logged
- Writes state/stores/clipboard_manager/<namespace>.json
- Publishes copy events to agent_message_bus topic "clipboard.{namespace}"

## Error Codes
- ERR_INVALID_INPUT: Invalid namespace, key, content too large
- ERR_PERMISSION_DENIED: ACL check failed
- ERR_TIMEOUT: Lock contention
- ERR_NOT_FOUND: Key not found (paste)
- ERR_QUOTA_EXCEEDED: Namespace entry limit

## Notes
- Integrates with: agent_message_bus (notifications), agent_session_registry (source_agent)
- Agents can share code snippets, file paths, JSON configs seamlessly
- Namespaces enable project/team isolation: "project:toolshed", "team:backend"
- History enables "what did I copy earlier?" workflows
- Designed for low-latency local sharing