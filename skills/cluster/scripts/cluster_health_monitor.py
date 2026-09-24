#!/usr/bin/env python3
"""cluster_health_monitor - poll node/job health for a cluster.
Reference backend: Kubernetes."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_lib"))
import toolshed_common as tc


def run(req):
    cluster_name, scope = req.get("cluster"), req.get("scope", "all")
    cluster, get_err = tc.get_entry("clusters.yaml", "clusters", cluster_name)
    if get_err:
        return tc.err(tc.ERR_INVALID_INPUT, get_err)
    if cluster.get("scheduler") != "kubernetes":
        return tc.err(tc.ERR_NOT_IMPLEMENTED, f"scheduler {cluster.get('scheduler')!r} not implemented; only 'kubernetes' is")
    if not tc.which("kubectl"):
        return tc.err(tc.ERR_NOT_IMPLEMENTED, "kubectl CLI not found on this machine")

    node_health, job_status, alerts = [], [], []
    if scope in ("nodes", "all"):
        out, err_out, code = tc.run_cmd(["kubectl", "get", "nodes", "--no-headers"], timeout=30)
        if code == 0:
            for line in out.splitlines():
                parts = line.split()
                if len(parts) >= 2:
                    node_health.append({"name": parts[0], "status": parts[1]})
                    if parts[1] != "Ready":
                        alerts.append(f"node {parts[0]} status={parts[1]}")
    if scope in ("jobs", "all"):
        sel = "--field-selector=status.phase!=Running,status.phase!=Succeeded"
        out, err_out, code = tc.run_cmd(["kubectl", "get", "pods", "--all-namespaces", sel, "--no-headers"], timeout=30)
        if code == 0:
            for line in out.splitlines():
                if line.strip():
                    job_status.append(line)
                    parts = line.split()
                    alerts.append(f"unhealthy pod: {parts[1] if len(parts) > 1 else line}")
    return tc.ok(cluster_snapshot={"node_health": node_health, "job_status": job_status}, alerts=alerts)


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))
