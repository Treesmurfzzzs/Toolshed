# Cluster Deploy

## Scenario
Check a Kubernetes cluster is healthy, run a batch job on it, and confirm it finished.

## Needs
- A `scheduler: kubernetes` entry in `clusters.yaml` (here `wsl-k3s`, from
  `deploy/wsl_remote_setup.py --with-k3s`; `via: wsl-ubuntu` runs kubectl inside WSL).
- The cluster skills in your role, with the cluster in `allowed_targets`.

## Flow

```python
from plugins import cluster_api as k8s

CLUSTER = "wsl-k3s"

print(k8s.nodes(CLUSTER, method="scheduler_api"))   # 1. nodes as the scheduler sees them
health = k8s.health(CLUSTER)                        # 2. gate: stop if anything is unhealthy
if health["alerts"]:
    raise SystemExit(f"not deploying: {health['alerts']}")

job = k8s.submit(CLUSTER, image="busybox", command="echo hello from toolshed")   # 3. run a job
print("submitted", job)

print(k8s.status(CLUSTER))                          # 4. pods not Running/Succeeded (empty = fine)
```

## Notes
- `health()` raises (instead of returning "no alerts") if kubectl can't reach the cluster. An unreachable
  cluster is never reported as healthy.
- `submit()` is not retried on timeout. Check `status()` before resubmitting, so you don't start the job twice.
- Nomad and Slurm entries return `ERR_NOT_IMPLEMENTED`.
