---
name: workspace_manager
category: local
agent: local_agent
protocol_version: 1.0
---

## Purpose
Manage persistent workspaces for multi-agent collaboration. Workspaces contain sources, agents, chats, and staging areas. Supports forking, multi-user access with roles, and live staging areas with CRDT-based real-time collaboration.

## Input Contract
- operation (enum: create|open|save|fork|close|list|add_source|remove_source|invite_user|remove_user|get_staging|update_staging|get_staging_users, required)
- workspace_id (string, optional) - auto-generated for create
- name (string, required for create) - workspace name
- description (string, optional) - workspace description
- source_ids (array[string], optional) - sources to include
- agent_ids (array[string], optional) - agents to include
- fork_from (string, optional) - workspace_id to fork from
- user (string, required for invite/remove_user) - username
- role (enum: owner|editor|viewer, optional, default editor) - user role
- staging_data (object, optional, for update_staging) - CRDT data to merge
- filter (object, optional, for list) - {owner?, name?}

## Output Contract
- workspace_id, name, created_at, owner (create)
- workspace_id, name, description, sources, agents, chats, created_at, updated_at, owner, users (open, get)
- workspace_id (fork, close)
- workspaces [{workspace_id, name, owner, created_at, updated_at, source_count, agent_count}] (list)
- workspace_id, source_id (add_source, remove_source)
- workspace_id, user, role (invite_user, remove_user)
- workspace_id, staging_data, version, users (get_staging, update_staging)
- users [{user, role, joined_at}] (get_staging_users)

## Validation Rules
- workspace_id format: [a-z][a-z0-9._-]{0,63}
- name required for create, max 100 chars
- source_ids must exist in source_manager
- agent_ids must exist in agent_orchestrator
- user must be valid system user
- role must be owner|editor|viewer
- Only owner can invite/remove users, close workspace
- Editor can modify staging, add sources
- Viewer can only read

## Retry Logic
- Transient errors: up to 3 attempts for read operations
- Write operations: fail immediately

## Side Effects
- Event emitted: `skill.action_performed`
- Audit entry: logged with timestamp, actor, workspace_id, action
- Writes: state/stores/workspace_manager/workspaces/{workspace_id}.json
- Staging CRDT in state/stores/workspace_manager/staging/{workspace_id}.json
- Publishes workspace events to agent_message_bus topic "workspace.{workspace_id}.events"

## Error Codes
- ERR_INVALID_INPUT: Invalid arguments, missing required fields
- ERR_PERMISSION_DENIED: ACL check failed, insufficient role
- ERR_TIMEOUT: Lock contention
- ERR_NOT_FOUND: Workspace, source, agent, or user not found
- ERR_CONFLICT: Workspace_id exists, user already invited
- ERR_QUOTA_EXCEEDED: Max workspaces reached

## Notes
- Integrates with: source_manager, agent_orchestrator, agent_message_bus, notebook_chat
- Staging uses CRDT (Yjs-like) for conflict-free concurrent editing
- Auto-save every 30 seconds (configurable)
- Fork creates independent copy with shared history
- Multi-user with role-based access control