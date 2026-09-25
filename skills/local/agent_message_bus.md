---
name: agent_message_bus
category: local
agent: local_agent
protocol_version: 1.0
---

## Purpose
Pub/sub message bus for asynchronous communication between AI agents (Claude Code, Opencode, custom agents). Agents publish to topics and subscribe to receive messages, enabling event-driven workflows, real-time collaboration, and decoupled coordination without direct coupling.

## Input Contract
- operation (enum: publish|subscribe|unsubscribe|list_topics|list_subscriptions|history, required)
- topic (string, required for publish, subscribe, unsubscribe, history) - topic name, format: [a-z][a-z0-9._-]{0,63}
- payload (any, required for publish) - JSON-serializable message content
- subscriber_id (string, required for subscribe, unsubscribe) - unique identifier for the subscribing agent/session
- filter (object, optional) - JSONPath-like filter for subscribe; only matching messages delivered
- from_offset (integer, optional, default 0) - for history: start offset
- limit (integer, optional, default 100, max 1000) - for history/list: max entries returned
- ttl_sec (integer, optional, default 3600) - for publish: message time-to-live in seconds
- ack (boolean, optional, default false) - for publish: wait for at least one subscriber to acknowledge

## Output Contract
- topic, message_id, timestamp, delivered_to (publish)
- topic, subscriber_id, subscription_id (subscribe)
- topic, subscriber_id (unsubscribe)
- topics [{topic, subscriber_count, message_count, last_message_at}] (list_topics)
- subscriptions [{subscription_id, topic, subscriber_id, filter, created_at}] (list_subscriptions)
- messages [{message_id, topic, payload, publisher_id, timestamp, acknowledged_by[]}] (history)

## Validation Rules
- topic must match ^[a-z][a-z0-9._-]{0,63}$
- subscriber_id must match ^[a-zA-Z][a-zA-Z0-9._-]{0,63}$ (agent identifier, e.g., "claude-code-1", "opencode-main")
- payload must be JSON-serializable; max size 64 KB per message
- filter uses simplified JSONPath: $.field.subfield, $.array[*], $.field == "value"
- TTL capped at 86400 (24 hours); messages auto-expire and are purged
- Maximum 1000 messages retained per topic (FIFO eviction)
- Maximum 50 concurrent subscriptions per topic

## Retry Logic
- Transient errors: up to 3 attempts for list_topics, list_subscriptions, history (read-only)
- publish/subscribe/unsubscribe are not retried (side effects); return ERR_TIMEOUT on lock contention

## Side Effects
- Event emitted: `skill.action_performed` with {operation, topic, subscriber_id?, message_id?}
- Audit entry: logged with timestamp, actor, operation, topic, outcome
- Writes state/stores/agent_message_bus/<topic>.json (messages) and state/stores/agent_message_bus/_subscriptions.json
- Background cleanup purges expired messages every 60 seconds

## Error Codes
- ERR_INVALID_INPUT: Invalid topic, subscriber_id, payload too large, bad filter syntax
- ERR_PERMISSION_DENIED: ACL check failed (topic-level permissions in config/permissions.yaml)
- ERR_TIMEOUT: Lock contention on topic or subscription store
- ERR_NOT_FOUND: Topic or subscription does not exist (for unsubscribe, history)
- ERR_QUOTA_EXCEEDED: Message size, retention, or subscription limits exceeded

## Notes
- Integrates with: shared_store (uses same locking/atomic write), session_dispatch (long-running subscribers), audit_logger
- Config keys: message_bus.max_message_size, message_bus.max_retention_per_topic, message_bus.default_ttl_sec, message_bus.cleanup_interval_sec
- Publisher attribution: uses TOOLSHED_ACTOR or dispatching actor as publisher_id
- Delivery guarantee: at-least-once; subscribers should be idempotent
- Designed for low-latency local communication; not a durable queue (use external broker for persistence across restarts)
- Topic ACLs in config/permissions.yaml: roles can have allowed_topics (publish/subscribe/both)