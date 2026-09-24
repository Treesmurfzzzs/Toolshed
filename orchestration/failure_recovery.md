# failure_recovery

## Purpose
Checkpoint-based recovery; per-failure-type escalation table; retries are idempotent.

## Design
- Failure table: network split -> mark remote degraded, retry w/ backoff, escalate to hypervisor_agent; VM crash mid-provision -> retry from last checkpoint, emit incident; cluster quorum loss -> read-only mode, escalate to safety_agent; permission escalation attempt -> deny + security incident; disk full on sandbox -> cleanup, then escalate if unresolved
- Checkpointing: state_registry snapshot before each major multi-step action
- On restart: read last checkpoint per in-flight resource_id, retry or roll back
- Every skill's retry logic must be idempotent (re-running the same action is safe)

## Integration Points
- Upstream: user intent via safety_agent
- Downstream: all domain agents
