---
name: studio_producer
category: local
agent: local_agent
protocol_version: 1.0
---

## Purpose
Generate studio-quality productions from workspace sources using agent orchestration. Templates include podcasts, study guides, FAQs, timelines, briefings, reports, newsletters, and custom Jinja2 templates. Orchestrates multiple agents to research, write, review, and format productions.

## Input Contract
- operation (enum: generate|preview|export|list_templates|create_template|delete_template, required)
- template_id (string, required for generate, preview, export, delete_template) - template identifier
- workspace_id (string, optional) - workspace to source materials from
- source_ids (array[string], optional) - specific sources to use
- parameters (object, optional) - template parameters (topic, audience, length, tone, etc.)
- format (enum: markdown|html|pdf|audio, optional, default markdown) - output format
- workspace_id (string, required for preview) - workspace to generate from
- template_content (string, required for create_template) - Jinja2 template content
- template_name (string, required for create_template) - template name
- template_description (string, optional) - template description
- template_category (string, optional) - category for organization

## Output Contract
- production_id, content, format, metadata, created_at (generate)
- preview_url, content_preview (preview)
- export_path, format (export)
- templates [{template_id, name, category, description, created_at}] (list_templates)
- template_id (create_template, delete_template)

## Validation Rules
- template_id must exist for generate/preview/export/delete
- workspace_id must exist in workspace_manager
- source_ids must exist in source_manager
- format must be valid enum
- parameters must match template schema

## Retry Logic
- Transient errors: up to 3 attempts for model_gateway calls
- Generation: not retried (long-running, non-idempotent)
- Export: not retried

## Side Effects
- Event emitted: `skill.action_performed`
- Audit entry: logged with timestamp, actor, production_id, template
- Writes: state/stores/studio_producer/productions/{production_id}.json
- Templates in state/stores/studio_producer/templates/{template_id}.json
- Publishes production events to agent_message_bus topic "studio.{workspace_id}.productions"

## Error Codes
- ERR_INVALID_INPUT: Invalid template, parameters, workspace, sources
- ERR_PERMISSION_DENIED: ACL check failed
- ERR_TIMEOUT: Generation exceeded timeout
- ERR_NOT_FOUND: Template, workspace, or source not found
- ERR_CONFLICT: Template_id exists
- ERR_QUOTA_EXCEEDED: Max productions reached

## Notes
- Integrates with: agent_orchestrator (multi-agent generation), workspace_manager (sources), model_gateway (LLM calls), source_manager (grounding)
- Templates use Jinja2 with access to: sources, agents, workspace, parameters
- Podcast template: generates two-host dialogue script
- Study guide: structured learning material with sections, exercises
- FAQ: extracts Q&A from sources
- Timeline: chronological event extraction
- Briefing: executive summary with key points
- Report: structured analysis with findings
- Newsletter: curated digest format
- Audio export: uses TTS via model_gateway or external TTS
- Templates stored in state/stores/studio_producer/templates/