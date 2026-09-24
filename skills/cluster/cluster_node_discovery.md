---
name: cluster_node_discovery
category: cluster
agent: cluster_agent
protocol_version: 1.0
---

## Purpose
Discover cluster nodes via subnet scan, mDNS, Consul, or scheduler API (K8s/Nomad).

## Input Contract
- cluster (string, required; key into clusters.yaml)
- method (enum: config|subnet_scan|mdns|scheduler_api, optional)

## Output Contract
- node_list [{name, ip, role, health}]

## Validation Rules
- subnet_scan requires an explicit opt-in flag in clusters.yaml (network scans are sensitive)

## Retry Logic
- Transient errors: up to 3 attempts, exponential backoff.
- Permanent errors: fail immediately with reason.

## Side Effects
- Event emitted: `skill.action_performed`
- Audit entry: logged with timestamp, user, outcome.

## Error Codes
- `ERR_INVALID_INPUT`: Input validation failed.
- `ERR_PERMISSION_DENIED`: ACL check failed.
- `ERR_TIMEOUT`: Operation exceeded timeout.

## Notes
- Integrates with: cluster_health_monitor
- Config keys: clusters.yaml, cluster.discovery_method_default
- Implementation: scripts/cluster_node_discovery.py (Kubernetes via kubectl; subnet_scan is a stdlib TCP sweep, opt-in only)
