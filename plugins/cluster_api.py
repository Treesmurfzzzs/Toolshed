"""cluster_api plugin - wraps cluster_agent (cluster_node_discovery, cluster_job_dispatch,
cluster_health_monitor, cluster_sync). `cluster` is a name from config/clusters.yaml."""
from ._base import call, choose, require

SKILL = "cluster_api"


def nodes(cluster, method="config", actor=None):
    """config (clusters.yaml list) | scheduler_api (ask the scheduler) | subnet_scan."""
    require(SKILL, cluster=cluster)
    choose(SKILL, "method", method, ("config", "scheduler_api", "subnet_scan"))
    return call("cluster_node_discovery", {"cluster": cluster, "method": method}, actor=actor)["node_list"]


def submit(cluster, image, command, resources=None, actor=None):
    """Submit a batch job; returns its job id."""
    require(SKILL, cluster=cluster, image=image, command=command)
    spec = {"image": image, "command": command, "resources": resources}
    return call("cluster_job_dispatch", {"cluster": cluster, "job_spec": {k: v for k, v in spec.items() if v}},
                actor=actor)["job_id"]


def health(cluster, actor=None):
    """{node_health, job_status, alerts} - alerts is empty when everything is Ready/Running."""
    require(SKILL, cluster=cluster)
    result = call("cluster_health_monitor", {"cluster": cluster, "scope": "all"}, actor=actor)
    return {**result["cluster_snapshot"], "alerts": result["alerts"]}


def status(cluster, actor=None):
    """Pods that are neither Running nor Succeeded."""
    require(SKILL, cluster=cluster)
    return call("cluster_health_monitor", {"cluster": cluster, "scope": "jobs"},
                actor=actor)["cluster_snapshot"]["job_status"]


def sync(cluster, key, value, actor=None):
    """Push one config value to every node; returns the applied version."""
    require(SKILL, cluster=cluster, key=key, value=value)
    return call("cluster_sync", {"cluster": cluster, "config_key": key, "value": value}, actor=actor)["version"]
