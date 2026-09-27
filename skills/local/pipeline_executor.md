---
name: pipeline_executor
category: local
agent: local_agent
protocol_version: 1.0
---

## Purpose
Execute complex pipelines with advanced control flow: parallel execution, conditional branches, loops, data transformation between steps, and checkpointing. Extends agent_workflow_coordinator with pipeline-specific patterns (map/reduce, fan-out/fan-in, retries with backoff, timeouts).

## Input Contract
- operation (enum: run|status|cancel|pause|resume|retry|get_log|list, required)
- pipeline_id (string, required for status, cancel, pause, resume, retry, get_log) - format: [a-z][a-z0-9._-]{0,63}
- definition (object, required for run) - pipeline definition:
    - name (string, required)
    - version (string, optional, default "1.0")
    - input_schema (object, optional) - JSON schema for input validation
    - output_schema (object, optional) - JSON schema for output validation
    - steps (array[object], required) - pipeline steps:
        - id (string, required)
        - name (string, required)
        - type (enum: skill|agent|transform|parallel|conditional|loop|subpipeline, required)
        - skill (string, optional) - for type=skill
        - agent_id (string, optional) - for type=agent
        - command (string, optional) - for type=agent
        - transform (string, optional) - for type=transform: Python expression using `input` variable
        - branches (array[object], optional) - for type=conditional:
            - condition (string, required) - expression using `input`
            - steps (array[string], required) - step IDs to run if true
        - parallel_steps (array[string], optional) - for type=parallel: step IDs to run in parallel
        - iterator (string, optional) - for type=loop: expression evaluating to array
        - loop_steps (array[string], optional) - for type=loop: step IDs to repeat
        - subpipeline_id (string, optional) - for type=subpipeline
        - depends_on (array[string], optional) - step IDs this depends on
        - retry_policy (object, optional): {max_attempts, backoff_sec, retry_on, timeout_sec}
        - timeout_sec (integer, optional, default 300)
        - on_failure (enum: stop|continue|compensate, optional, default stop)
        - output_mapping (object, optional) - rename/map step output fields
    - globals (object, optional) - global variables accessible to all steps
- input (object, optional, for run) - pipeline input data
- globals (object, optional, for run) - override globals
- filter (object, optional, for list) - {status?, name?}
- step_id (string, required for retry) - step to retry from

## Output Contract
- pipeline_id, status, started_at, progress (run)
- pipeline_id, name, version, status, created_at, started_at, completed_at, progress, output (status, get_log)
- pipelines [{pipeline_id, name, version, status, created_at, started_at, completed_at}] (list)
- pipeline_id (cancel, pause, resume)

## Validation Rules
- pipeline_id format: [a-z][a-z0-9._-]{0,63}
- Step IDs unique, format: [a-z][a-z0-9._-]{0,63}
- All depends_on references must exist
- No circular dependencies
- Conditional branches must have condition + steps
- Parallel steps must be independent (no inter-dependencies)
- Loop iterator must evaluate to array
- Transform expressions: Python with `input` dict, `globals` dict, `step_outputs` dict
- Max 100 steps per pipeline
- Max 10 concurrent pipelines per actor

## Retry Logic
- Transient errors: up to 3 attempts for status, list, get_log (read-only)
- Step-level retries governed by retry_policy
- Pipeline-level retry (retry operation) not retried

## Side Effects
- Event emitted: skill.action_performed
- Audit entry: logged
- Writes state/stores/pipeline_executor/pipelines/<pipeline_id>.json
- Publishes step events to agent_message_bus topic "pipeline.{pipeline_id}.steps"
- Checkpoints after each step completion

## Error Codes
- ERR_INVALID_INPUT: Invalid definition, circular deps, missing refs, schema validation failed
- ERR_PERMISSION_DENIED: ACL check failed
- ERR_TIMEOUT: Step timeout, lock contention
- ERR_NOT_FOUND: Pipeline or step not found
- ERR_CONFLICT: Pipeline_id exists, pipeline not pausable
- ERR_PRECONDITION_FAILED: Dependency failed, condition error
- ERR_QUOTA_EXCEEDED: Too many pipelines/steps

## Notes
- Integrates with: agent_workflow_coordinator (skill/agent steps), agent_session_registry (agent steps), agent_message_bus (events), token_budget_manager (track usage)
- Transform steps: pure Python expressions, no imports, sandboxed
- Parallel execution: up to 10 concurrent steps
- Loop: maps over array, collects results
- Subpipeline: nested pipeline execution with isolated scope
- Checkpointing enables resume from failure point
- Designed for data processing pipelines, CI/CD, ETL, ML workflows