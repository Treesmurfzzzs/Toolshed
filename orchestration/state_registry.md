# state_registry

## Purpose
Tracks live resources {id -> state, owner, lock, ttl} for machines, VMs, and jobs; single source of truth queried by all agents.

## Design
- Schema: `resource_id -> {type, state, owner, lock, ttl, updated_at}`
- Write-through: every state-changing action updates the registry before returning
- Query API: by type, by owner, by state, by resource_id prefix
- Background TTL sweep expires stale locks/reservations

## Integration Points
- Upstream: user intent via safety_agent
- Downstream: all domain agents
