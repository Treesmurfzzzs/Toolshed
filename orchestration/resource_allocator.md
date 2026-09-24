# resource_allocator

## Purpose
Reserves and releases CPU, memory, disk, and network capacity; rejects overallocation; exposes can_fit(job_spec).

## Design
- Tracks capacity per machine/hypervisor/cluster node: {cpu, mem, disk, network} total vs. reserved
- `can_fit(target, spec) -> bool`, checked before every provisioning or dispatch action
- `reserve()` on action start, `release()` on completion or failure
- Overallocation attempt returns deny + a suggested alternate target if one fits

## Integration Points
- Upstream: user intent via safety_agent
- Downstream: all domain agents
