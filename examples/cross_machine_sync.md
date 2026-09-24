# Cross Machine Sync

## Scenario
Keep one setting consistent across machines: push a config file to each SSH machine, verify it landed, and
record who changed what so other Claude sessions can see it.

## Needs
- Entries in `machines.yaml` (here `wsl-ubuntu`) with the remote skills allowed for them.
- For a Kubernetes-wide value, a cluster entry and `cluster_sync` (ConfigMap `toolshed-sync`).

## Flow

```python
from plugins import remote_access as remote, cluster_api as k8s
import sys; sys.path.insert(0, "agents/runtime"); import toolshed_runtime as rt

MACHINES = ["wsl-ubuntu"]
PATH, CONTENT = "/tmp/toolshed-app.conf", "log_level = info\n"

for m in MACHINES:
    remote.write(m, PATH, CONTENT)                          # 1. push (scp, UTF-8)
    assert remote.read(m, PATH) == CONTENT, m               # 2. verify by reading back

rt.dispatch("shared_store", {"operation": "put", "namespace": "sync", "key": PATH,   # 3. leave a note
                             "value": {"content": CONTENT, "machines": MACHINES}})

# cluster-wide: one ConfigMap key, versioned by Kubernetes
# print(k8s.sync("wsl-k3s", "log_level", "info"))
```

## Notes
- Machines are updated one after another. If one fails, the loop stops there and the audit log shows which
  machines already have the new file. Re-running is safe, since writing the same content is idempotent.
- `shared_store` entries record who wrote them and when (`by`, `updated_at`), so a second session can check
  `get` before starting its own sync.
