---
name: agent_workflow_coordinator
category: local
agent: local_agent
protocol_version: 1.0
---

## Purpose
Run a multi-step workflow - a DAG of steps - across Toolshed skills and AI agents, such as analyze -> implement -> test -> review. Skill steps are run through the runtime with their own permission check; agent steps are claimed and completed by the assigned agent. It supports dependencies, templated data flow between steps, checkpoints, pause/resume, retry of failed steps and a stop/continue/compensate failure policy.

## Input Contract
- operation (enum: create|start|pause|resume|advance|cancel|status|list|get_log|retry_step|claim_step|complete_step, required)
- workflow_id (string, required except for list) - [a-z][a-z0-9._-]{0,63}
- definition (map, required for create):
    - name (string), version (string, default "1.0")
    - steps (list of 1-50) - each: id ([a-z][a-z0-9._-]{0,63}), name, and exactly one of
        skill (a Toolshed skill, not this one) with payload (map), or
        agent_id (an agent from agent_session_registry) with command (text for that agent);
      depends_on (list of step ids), timeout_sec (default 300, max 3600),
      retry_policy {max_attempts 1-5 (default 1), backoff_sec 0-30, retry_on (default [ERR_TIMEOUT])}
    - on_failure (enum: stop|continue|compensate, default stop)
    - compensation_steps (list of skill steps) - run in reverse order when a compensate workflow fails
- input (map, optional) - create/start: available to payloads as ${input.<field>}
- step_id (string, required for retry_step, claim_step, complete_step)
- agent_id (string, required for claim_step, complete_step) - must be the step's agent
- output (any JSON, complete_step) / error (string, complete_step) - result reported by the agent
- filter (map, optional) - list: {status?, name?}

## Output Contract
- create: workflow_id, created_at, steps (ids)
- every other operation except list/get_log: workflow_id, name, version, owner, workflow_status
  (created|running|paused|completed|failed|cancelled), created_at, started_at, completed_at,
  progress {done, total, completed, failed[], waiting_on_agents[]}
- get_log: the same plus steps [{id, name, skill, agent_id, state (pending|running|completed|failed|skipped),
  attempts, started_at, completed_at, claimed_at, output, error, ...}] and compensation_log
- list: workflows [summary as above]

## Validation Rules
- unique step ids, known dependencies, no cycles, exactly one of skill/agent_id, known skills only, no self-recursion, compensation steps are skill steps
- at most 10 created/running/paused workflows per actor
- start: every agent named by a step must be live in agent_session_registry
- claim_step: only the assigned, live agent, only when the step's dependencies are complete
- payload templates: ${input.x.y}, ${steps.<id>.output.x}, ${workflow_id}; a string that is exactly one reference keeps the value's type. An unresolvable reference fails that step.

## Retry Logic
- status, list and get_log are read-only and retried by the runtime; nothing else is.
- A step's retry_policy is honoured only when that step's call is read-only (runtime `is_read_only`) - a write is never replayed. Otherwise the step fails after one attempt and says why.

## Side Effects
- Writes state/stores/agent_workflow_coordinator/<workflow_id>.json - checkpointed before and after every step; the lock is never held while a step runs
- Each skill step is a full dispatch() as the actor whose call advanced the workflow: permission check, routing, audit, events
- Publishes step and workflow events to the agent_message_bus topic `workflow.<workflow_id>.steps` (best effort)

## Error Codes
- ERR_INVALID_INPUT: bad definition, unknown workflow/step, wrong state for the operation, agent not registered/assigned
- ERR_PERMISSION_DENIED: the runtime's permission check refused the call (a refused *step* fails that step instead)
- ERR_TIMEOUT: the workflow file stayed locked

## Notes
- No daemon: a workflow advances when start, resume, advance, retry_step or complete_step is called. Each call runs ready skill steps for up to 10 minutes; if work remains, call advance again.
- Agent steps are never executed on an agent's behalf - the agent polls (status / the workflow topic), claims, works, completes.
- A running step with no result after 2 x timeout_sec is failed as stalled.
- Steps run one at a time in dependency order.
- Implementation: scripts/agent_workflow_coordinator.py, storage helpers in skills/_lib/agent_bus.py
