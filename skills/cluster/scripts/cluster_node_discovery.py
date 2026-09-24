#!/usr/bin/env python3
"""cluster_node_discovery - discover cluster nodes.
Reference backend: Kubernetes via `kubectl` (scheduler: kubernetes).
method=config reads a static node list from clusters.yaml. method=subnet_scan
is a best-effort TCP-connect sweep (stdlib socket, capped at /24) that must
be explicitly opted into via allow_subnet_scan: true."""
import ipaddress, socket, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_lib"))
import toolshed_common as tc


def _config_nodes(cluster):
    return tc.ok(node_list=[{"name": n, "ip": None, "role": "unknown", "health": "unknown"}
                             for n in (cluster.get("nodes") or [])])


def _k8s_nodes(cluster):
    missing = tc.backend_missing(cluster, "kubectl")
    if missing:
        return tc.err(tc.ERR_NOT_IMPLEMENTED, missing)
    cols = "custom-columns=NAME:.metadata.name,ROLE:.metadata.labels.kubernetes\\.io/role,STATUS:.status.conditions[-1].type"
    out, err_out, code = tc.run_backend(cluster, ["kubectl", "get", "nodes", "-o", cols, "--no-headers"], timeout=30)
    if code != 0:
        return tc.err(tc.ERR_INVALID_INPUT, err_out)
    nodes = []
    for line in out.splitlines():
        parts = line.split()
        if parts:
            nodes.append({"name": parts[0], "ip": None,
                          "role": parts[1] if len(parts) > 1 else "unknown",
                          "health": parts[2] if len(parts) > 2 else "unknown"})
    return tc.ok(node_list=nodes)


def _subnet_scan(cluster, port=22, max_hosts=254):
    cidr = cluster.get("scan_cidr")
    if not cidr:
        return tc.err(tc.ERR_INVALID_INPUT, "clusters.yaml entry has no scan_cidr set for subnet_scan")
    net = ipaddress.ip_network(cidr, strict=False)
    if net.num_addresses - 2 > max_hosts:
        return tc.err(tc.ERR_INVALID_INPUT, f"subnet too large for a scan (max /24, got {cidr})")
    found = []
    for ip in list(net.hosts())[:max_hosts]:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.2)
            if s.connect_ex((str(ip), port)) == 0:
                found.append({"name": str(ip), "ip": str(ip), "role": "unknown", "health": "reachable"})
    return tc.ok(node_list=found)


def run(req):
    cluster_name, method = req.get("cluster"), req.get("method", "config")
    cluster, get_err = tc.get_entry("clusters.yaml", "clusters", cluster_name)
    if get_err:
        return tc.err(tc.ERR_INVALID_INPUT, get_err)

    if method == "config":
        return _config_nodes(cluster)
    if method == "scheduler_api":
        if cluster.get("scheduler") != "kubernetes":
            return tc.err(tc.ERR_NOT_IMPLEMENTED, f"scheduler {cluster.get('scheduler')!r} not implemented; only 'kubernetes' is")
        return _k8s_nodes(cluster)
    if method == "subnet_scan":
        if not cluster.get("allow_subnet_scan"):
            return tc.err(tc.ERR_PERMISSION_DENIED, "subnet_scan requires allow_subnet_scan: true in clusters.yaml")
        return _subnet_scan(cluster)
    if method == "mdns":
        return tc.err(tc.ERR_NOT_IMPLEMENTED, "mdns discovery not yet implemented")
    return tc.err(tc.ERR_INVALID_INPUT, f"unknown method: {method!r}")


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))
