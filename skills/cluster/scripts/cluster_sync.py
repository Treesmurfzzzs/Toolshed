#!/usr/bin/env python3
"""cluster_sync - broadcast/reconcile a config value across cluster nodes.
Reference backend: Kubernetes ConfigMap (strategy: broadcast only; crdt and
consensus strategies are not implemented)."""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_lib"))
import toolshed_common as tc


def run(req):
    cluster_name, config_key, value = req.get("cluster"), req.get("config_key"), req.get("value")
    strategy = req.get("strategy", "broadcast")
    if not config_key or value is None:
        return tc.err(tc.ERR_INVALID_INPUT, "config_key and value are required")
    if strategy != "broadcast":
        return tc.err(tc.ERR_NOT_IMPLEMENTED, f"strategy {strategy!r} not implemented; only 'broadcast' is")
    cluster, get_err = tc.get_entry("clusters.yaml", "clusters", cluster_name)
    if get_err:
        return tc.err(tc.ERR_INVALID_INPUT, get_err)
    if cluster.get("scheduler") != "kubernetes":
        return tc.err(tc.ERR_NOT_IMPLEMENTED, f"scheduler {cluster.get('scheduler')!r} not implemented; only 'kubernetes' is")
    missing = tc.backend_missing(cluster, "kubectl")
    if missing:
        return tc.err(tc.ERR_NOT_IMPLEMENTED, missing)

    namespace = cluster.get("default_namespace", "default")
    cm_name = "toolshed-sync"
    manifest = {"apiVersion": "v1", "kind": "ConfigMap",
                "metadata": {"name": cm_name, "namespace": namespace},
                "data": {config_key: json.dumps(value)}}
    out, err_out, code = tc.run_backend(cluster, ["kubectl", "apply", "-f", "-"], timeout=30, input_text=json.dumps(manifest))
    if code != 0:
        return tc.err(tc.ERR_INVALID_INPUT, err_out or out)
    ver_out, _, ver_code = tc.run_backend(cluster, ["kubectl", "get", "configmap", cm_name, "-n", namespace,
                                        "-o", "jsonpath={.metadata.resourceVersion}"], timeout=15)
    return tc.ok(sync_status="applied", version=ver_out.strip() if ver_code == 0 else None)


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))
