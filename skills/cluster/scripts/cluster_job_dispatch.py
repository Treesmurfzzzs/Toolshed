#!/usr/bin/env python3
"""cluster_job_dispatch - submit a job to the cluster scheduler.
Reference backend: Kubernetes (kubectl apply -f -). Nomad/Slurm are not yet
implemented."""
import json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_lib"))
import toolshed_common as tc


def run(req):
    cluster_name, job_spec = req.get("cluster"), req.get("job_spec")
    if not job_spec or not job_spec.get("image") or not job_spec.get("command"):
        return tc.err(tc.ERR_INVALID_INPUT, "job_spec.image and job_spec.command are required")
    cluster, get_err = tc.get_entry("clusters.yaml", "clusters", cluster_name)
    if get_err:
        return tc.err(tc.ERR_INVALID_INPUT, get_err)
    if cluster.get("scheduler") != "kubernetes":
        return tc.err(tc.ERR_NOT_IMPLEMENTED, f"scheduler {cluster.get('scheduler')!r} not implemented; only 'kubernetes' is")
    missing = tc.backend_missing(cluster, "kubectl")
    if missing:
        return tc.err(tc.ERR_NOT_IMPLEMENTED, missing)

    job_name = job_spec.get("name") or f"toolshed-job-{int(time.time())}"
    namespace = cluster.get("default_namespace", "default")
    resources = job_spec.get("resources") or {}
    command = job_spec["command"] if isinstance(job_spec["command"], list) else ["sh", "-c", job_spec["command"]]
    manifest = {
        "apiVersion": "batch/v1", "kind": "Job",
        "metadata": {"name": job_name, "namespace": namespace},
        "spec": {"backoffLimit": job_spec.get("backoff_limit", 1), "template": {"spec": {
            "containers": [{"name": "toolshed", "image": job_spec["image"], "command": command,
                             "resources": {"limits": resources} if resources else {}}],
            "restartPolicy": "Never"}}}}

    out, err_out, code = tc.run_backend(cluster, ["kubectl", "apply", "-f", "-"], timeout=30, input_text=json.dumps(manifest))
    if code != 0:
        return tc.err(tc.ERR_INVALID_INPUT, err_out or out)
    return tc.ok(job_id=job_name, job_status="submitted", submitted_at=time.time())


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))
