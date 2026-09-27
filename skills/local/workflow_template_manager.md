---
name: workflow_template_manager
category: local
agent: local_agent
protocol_version: 1.0
---

## Purpose
Manage reusable, parameterized workflow templates. Templates define workflow structure with placeholders that get resolved at instantiation time. Enables versioned, shareable workflow definitions that agents can instantiate with different parameters for different contexts.

## Input Contract
- operation (enum: create|get|list|update|delete|instantiate|validate|export|import, required)
- template_id (string, required for get, update, delete, instantiate, validate, export) - format: [a-z][a-z0-9._-]{0,63}
- name (string, optional, for create) - human-readable name
- description (string, optional) - template description
- version (string, optional, default "1.0.0") - semantic version
- definition (object, required for create, update) - workflow template definition:
    - parameters (array[object], optional) - parameter definitions:
        - name (string, required)
        - type (enum: string|integer|number|boolean|array|object, required)
        - description (string, optional)
        - default (any, optional)
        - required (boolean, optional, default false)
        - enum (array, optional) - allowed values
    - workflow (object, required) - template for agent_workflow_coordinator definition:
        - name (string, required)
        - steps (array[object], required) - steps with parameter interpolation:
            - id (string, required)
            - name (string, required)
            - agent_id (string, optional) - can use {{parameters.param_name}}
            - skill (string, optional)
            - command (string, optional) - can use {{parameters.param_name}}
            - payload (object, optional) - can use {{parameters.param_name}}
            - depends_on (array[string], optional)
            - retry_policy (object, optional)
            - timeout_sec (integer, optional)
            - condition (string, optional) - Jinja2-like condition for conditional execution
        - on_failure (enum: stop|continue|compensate, optional)
        - compensation_steps (array[object], optional)
    - metadata (object, optional) - tags, category, author, etc.
- parameters (object, required for instantiate) - parameter values to substitute
- filter (object, optional, for list) - {tag?, category?, author?}
- format (enum: json|yaml, optional, default json) - for export/import

## Output Contract
- template_id, name, version, created_at, updated_at (create, update)
- template_id, name, version, definition, metadata (get)
- templates [{template_id, name, version, description, tags, created_at, updated_at}] (list)
- template_id, name, version (delete)
- workflow_id, instantiated_definition (instantiate)
- valid, errors (validate)
- content (export)
- template_id (import)

## Validation Rules
- template_id format: [a-z][a-z0-9._-]{0,63}
- Parameter names: [a-z][a-z0-9_]{0,31}
- All required parameters must be provided at instantiate
- Parameter values must match declared types
- Workflow definition must be valid for agent_workflow_coordinator
- Condition expressions use simple syntax: {{param}} == "value", {{param}} > 5
- Max 50 parameters per template
- Max 100 templates

## Retry Logic
- Transient errors: up to 3 attempts for get, list, validate, export (read-only)
- Write operations not retried

## Side Effects
- Event emitted: skill.action_performed
- Audit entry: logged
- Writes state/stores/workflow_template_manager/templates/<template_id>.json
- On instantiate: calls agent_workflow_coordinator.create + start
- Publishes template events to agent_message_bus topic "workflow.templates"

## Error Codes
- ERR_INVALID_INPUT: Invalid template_id, parameter mismatch, invalid definition
- ERR_PERMISSION_DENIED: ACL check failed
- ERR_TIMEOUT: Lock contention
- ERR_NOT_FOUND: Template not found
- ERR_CONFLICT: Template_id already exists
- ERR_QUOTA_EXCEEDED: Too many templates, too many parameters

## Notes
- Integrates with: agent_workflow_coordinator (instantiation), agent_message_bus (events), agent_knowledge_share (template sharing)
- Templates are versioned; instantiate uses latest unless version specified
- Parameter interpolation uses {{param_name}} syntax in strings
- Conditions enable dynamic step inclusion/exclusion
- Export/import enables template portability across machines