---
name: workflow_deployer
category: local
agent: local_agent
protocol_version: 1.0
---

## Purpose
Package workflow templates and pipelines as deployable units: standalone executables, Docker images, scheduled tasks, or API endpoints. Enables "workflow as code" deployment with versioning, rollback, and environment promotion.

## Input Contract
- operation (enum: package|deploy|undeploy|list|status|logs|rollback|promote, required)
- deployment_id (string, required for deploy, undeploy, status, logs, rollback, promote) - format: [a-z][a-z0-9._-]{0,63}
- source (object, required for package) - what to package:
    - type (enum: template|pipeline|workflow, required)
    - template_id (string, optional) - for type=template
    - pipeline_id (string, optional) - for type=pipeline
    - workflow_id (string, optional) - for type=workflow
    - parameters (object, optional) - default parameters for template
- target (object, required for package, deploy) - deployment target:
    - type (enum: executable|docker|scheduled_task|api|script, required)
    - name (string, required) - deployment name
    - version (string, optional, default "1.0.0")
    - environment (enum: dev|staging|prod, optional, default dev)
    - schedule (object, optional, for scheduled_task): {cron?, interval_sec?, at?}
    - api_config (object, optional, for api): {port?, path?, auth?}
    - docker_config (object, optional, for docker): {base_image?, registry?, push?}
    - executable_config (object, optional, for executable): {entry_point?, icon?, hidden_imports?}
- config (object, optional) - runtime configuration:
    - env_vars (object, optional)
    - secrets (array[string], optional) - secret names to inject
    - resources (object, optional): {cpu?, memory_mb?, timeout_sec?}
    - retry_policy (object, optional)
    - notification_webhook (string, optional)
- filter (object, optional, for list) - {environment?, type?, status?}
- target_version (string, optional, for rollback) - version to rollback to
- target_env (string, optional, for promote) - environment to promote to

## Output Contract
- deployment_id, package_path, version, created_at (package)
- deployment_id, status, endpoint, schedule_id, container_id (deploy)
- deployment_id (undeploy, rollback, promote)
- deployments [{deployment_id, name, type, environment, version, status, created_at, updated_at}] (list)
- deployment_id, name, type, environment, version, status, config, logs_url, created_at, updated_at (status)
- logs [{timestamp, level, message}] (logs)

## Validation Rules
- deployment_id format: [a-z][a-z0-9._-]{0,63}
- source must have valid reference (template_id, pipeline_id, or workflow_id)
- target.type determines required fields
- For executable: requires PyInstaller
- For docker: requires Docker daemon
- For scheduled_task: Windows Task Scheduler
- For api: port must be available
- Environment must be one of: dev, staging, prod
- Version must be semver-like
- Max 50 deployments per environment

## Retry Logic
- Transient errors: up to 3 attempts for list, status, logs (read-only)
- Package/deploy/undeploy not retried

## Side Effects
- Event emitted: skill.action_performed
- Audit entry: logged
- Writes state/stores/workflow_deployer/deployments/<deployment_id>.json
- Creates artifacts in D:/toolshed_builds/deployments/<deployment_id>/
- For executable: uses app_packager skill
- For scheduled_task: uses scheduled_task_manager skill
- For docker: builds image, optionally pushes to registry
- Publishes deployment events to agent_message_bus topic "workflow.deployments"

## Error Codes
- ERR_INVALID_INPUT: Invalid source, target, config, missing requirements
- ERR_PERMISSION_DENIED: ACL check failed
- ERR_TIMEOUT: Build/deploy timeout, lock contention
- ERR_NOT_FOUND: Source template/pipeline/workflow not found, deployment not found
- ERR_CONFLICT: Deployment_id exists, port in use
- ERR_NOT_IMPLEMENTED: Target type not supported (docker on Windows without Docker)
- ERR_QUOTA_EXCEEDED: Too many deployments

## Notes
- Integrates with: app_packager (executables), scheduled_task_manager (tasks), workflow_template_manager, pipeline_executor
- Package creates immutable artifact with all dependencies
- Deploy creates running instance (process, container, task, API)
- Promote copies deployment to new environment with new config
- Rollback restores previous version
- Logs aggregated from skill executions
- Designed for CI/CD integration, workflow distribution, production deployment