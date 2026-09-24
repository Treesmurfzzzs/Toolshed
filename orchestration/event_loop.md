# event_loop

## Purpose
Central dispatcher; routes agent-emitted events; waits on state transitions; serializes critical actions.

## Design
- Maintains a queue of emitted events (`skill.*`, `agent.*`, `vm.*`, `job.*`, `cluster.*`)
- `wait_for(conditions[])` blocks the caller until every listed state_registry condition is true, or timeout
- Enforces one critical action per target resource at a time via state_registry locks
- Agents subscribe to event patterns; dispatcher fans out synchronously in subscription order

## Integration Points
- Upstream: user intent via safety_agent
- Downstream: all domain agents
