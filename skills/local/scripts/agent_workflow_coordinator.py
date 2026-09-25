#!/usr/bin/env python3
"""agent_workflow_coordinator - run a workflow (a DAG of steps) across Toolshed
skills and AI agents. See skills/local/agent_workflow_coordinator.md.

Two kinds of step:
  skill steps  run by the coordinator through the runtime's dispatch(), as the
               actor whose call is advancing the workflow - so every step gets its
               own permission check, routing and audit entry.
  agent steps  assigned to an agent from agent_session_registry. The agent claims
               the step (claim_step), does the work and reports back
               (complete_step). Nothing is executed on an agent's behalf.

There is no daemon. A workflow advances whenever start / resume / advance /
retry_step / complete_step is called: every ready skill step runs in dependency
order until the workflow finishes, waits on an agent, or the call's time budget
is spent. Step state is saved before and after each step (checkpointing) and the
file lock is never held while a step runs. A step retry (retry_policy) is only
honoured when the call is read-only - the same rule as the runtime's retries.
Workflow state is reported as `workflow_status` (`status` is the envelope key).
"""
import json
import re
import sys
import time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_lib"))
import toolshed_common as tc
import agent_bus as ab

SELF = "agent_workflow_coordinator"
OPS = ("create", "start", "pause", "resume", "advance", "cancel", "status", "list", "get_log",
       "retry_step", "claim_step", "complete_step")
ID = re.compile(r"^[a-z][a-z0-9._-]{0,63}$")
FAILURE_MODES = ("stop", "continue", "compensate")
TERMINAL = ("completed", "failed", "cancelled")
ACTIVE = ("created", "running", "paused")
MAX_STEPS = 50
MAX_ACTIVE_PER_ACTOR = 10
MAX_OUTPUT_BYTES = 64 * 1024
DEFAULT_STEP_TIMEOUT = 300
ADVANCE_BUDGET_SEC = 600          # the runtime gives this skill 900s; leave room to save
TEMPLATE = re.compile(r"\$\{([^}]+)\}")


def _runtime():
    runtime_dir = str(tc.toolshed_root() / "agents" / "runtime")
    if runtime_dir not in sys.path:
        sys.path.insert(0, runtime_dir)
    import toolshed_runtime
    return toolshed_runtime


def _path(workflow_id):
    return ab.store_dir(SELF) / f"{workflow_id}.json"


def _fail(message):
    return tc.err(tc.ERR_INVALID_INPUT, message)


# ---------------------------------------------------------------- definition

def _normalise_step(raw, known_skills, compensation=False):
    """Validated, normalised step dict, or an error message."""
    if not isinstance(raw, dict):
        return "each step must be an object"
    sid = raw.get("id")
    if not isinstance(sid, str) or not ID.match(sid):
        return "each step needs an id matching [a-z][a-z0-9._-]{0,63}"
    skill, agent_id = raw.get("skill"), raw.get("agent_id")
    if bool(skill) == bool(agent_id):
        return f"step {sid}: give exactly one of skill or agent_id"
    if compensation and agent_id:
        return f"compensation step {sid}: must be a skill step"
    if skill and skill not in known_skills:
        return f"step {sid}: unknown skill {skill!r}"
    if skill == SELF:
        return f"step {sid}: a workflow can't run {SELF} itself"
    if agent_id and not ID.match(str(agent_id)):
        return f"step {sid}: agent_id must match [a-z][a-z0-9._-]{{0,63}}"
    depends = raw.get("depends_on") or []
    if not isinstance(depends, list) or not all(isinstance(d, str) for d in depends):
        return f"step {sid}: depends_on must be a list of step ids"
    payload = raw.get("payload") or {}
    if not isinstance(payload, dict):
        return f"step {sid}: payload must be an object"
    policy = raw.get("retry_policy") or {}
    try:
        timeout = max(1, min(int(raw.get("timeout_sec") or DEFAULT_STEP_TIMEOUT), 3600))
        policy = {"max_attempts": max(1, min(int(policy.get("max_attempts", 1)), 5)),
                  "backoff_sec": max(0, min(float(policy.get("backoff_sec", 5)), 30)),
                  "retry_on": list(policy.get("retry_on") or [tc.ERR_TIMEOUT])}
    except (TypeError, ValueError, AttributeError):
        return f"step {sid}: timeout_sec / retry_policy must be numbers"
    return {"id": sid, "name": str(raw.get("name") or sid), "skill": skill, "agent_id": agent_id,
            "command": raw.get("command"), "payload": payload, "depends_on": depends,
            "retry_policy": policy, "timeout_sec": timeout, "state": "pending", "attempts": 0,
            "started_at": None, "completed_at": None, "claimed_at": None, "output": None, "error": None}


def _check_dag(steps):
    ids = [s["id"] for s in steps]
    if len(set(ids)) != len(ids):
        return "step ids must be unique"
    known = set(ids)
    for s in steps:
        missing = [d for d in s["depends_on"] if d not in known]
        if missing:
            return f"step {s['id']} depends on unknown step(s) {', '.join(missing)}"
    indegree = {s["id"]: len(set(s["depends_on"])) for s in steps}
    ready = [i for i, n in indegree.items() if n == 0]
    seen = 0
    while ready:
        current = ready.pop()
        seen += 1
        for s in steps:
            if current in s["depends_on"]:
                indegree[s["id"]] -= 1
                if indegree[s["id"]] == 0:
                    ready.append(s["id"])
    return None if seen == len(steps) else "workflow has a dependency cycle"


def _create(req):
    definition, workflow_id = req.get("definition"), req.get("workflow_id")
    if not isinstance(definition, dict):
        return _fail("definition (object) is required")
    if not isinstance(workflow_id, str) or not ID.match(workflow_id):
        return _fail("workflow_id must match [a-z][a-z0-9._-]{0,63}")
    raw_steps = definition.get("steps")
    if not isinstance(raw_steps, list) or not 1 <= len(raw_steps) <= MAX_STEPS:
        return _fail(f"definition.steps must be a list of 1-{MAX_STEPS} steps")
    on_failure = definition.get("on_failure", "stop")
    if on_failure not in FAILURE_MODES:
        return _fail(f"on_failure must be one of {', '.join(FAILURE_MODES)}")
    known = set(_runtime().discover_skills())
    steps, compensation = [], []
    for raw, target, is_comp in [(r, steps, False) for r in raw_steps] + \
            [(r, compensation, True) for r in definition.get("compensation_steps") or []]:
        step = _normalise_step(raw, known, is_comp)
        if isinstance(step, str):
            return _fail(step)
        target.append(step)
    error = _check_dag(steps)
    if error:
        return _fail(error)
    actor = ab.actor()
    path = _path(workflow_id)
    with tc.file_lock(path):
        if path.exists():
            return _fail(f"workflow {workflow_id!r} already exists")
        active = sum(1 for p in ab.store_dir(SELF).glob("*.json")
                     if (w := ab.load(p, {})).get("owner") == actor and w.get("state") in ACTIVE)
        if active >= MAX_ACTIVE_PER_ACTOR:
            return _fail(f"{actor} already has {MAX_ACTIVE_PER_ACTOR} active workflows")
        workflow = {"workflow_id": workflow_id, "name": str(definition.get("name") or workflow_id),
                    "version": str(definition.get("version") or "1.0"), "owner": actor, "state": "created",
                    "on_failure": on_failure, "input": req.get("input") or {}, "steps": steps,
                    "compensation_steps": compensation, "compensation_log": [],
                    "created_at": ab.now(), "started_at": None, "completed_at": None}
        ab.save(path, workflow)
    return tc.ok(workflow_id=workflow_id, created_at=workflow["created_at"], steps=[s["id"] for s in steps])


# ---------------------------------------------------------------- templating

def _lookup(ref, workflow):
    if ref == "workflow_id":
        return workflow["workflow_id"]
    parts = ref.split(".")
    if parts[0] == "input":
        value, rest = workflow["input"], parts[1:]
    elif parts[0] == "steps" and len(parts) >= 3 and parts[2] == "output":
        step = next((s for s in workflow["steps"] if s["id"] == parts[1]), None)
        if step is None or step["state"] != "completed":
            raise KeyError(f"${{{ref}}}: step {parts[1]!r} has no output yet")
        value, rest = step["output"], parts[3:]
    else:
        raise KeyError(f"${{{ref}}}: use input.<field>, steps.<id>.output.<field> or workflow_id")
    for part in rest:
        if isinstance(value, dict) and part in value:
            value = value[part]
        elif isinstance(value, list) and part.isdigit() and int(part) < len(value):
            value = value[int(part)]
        else:
            raise KeyError(f"${{{ref}}}: {part!r} not found")
    return value


def _render(value, workflow):
    """${...} in payload strings; a string that is exactly one reference keeps the value's type."""
    if isinstance(value, dict):
        return {k: _render(v, workflow) for k, v in value.items()}
    if isinstance(value, list):
        return [_render(v, workflow) for v in value]
    if not isinstance(value, str):
        return value
    whole = TEMPLATE.fullmatch(value)
    if whole:
        return _lookup(whole.group(1), workflow)

    def text(m):
        found = _lookup(m.group(1), workflow)
        return found if isinstance(found, str) else json.dumps(found)
    return TEMPLATE.sub(text, value)


# ---------------------------------------------------------------- state machine

def _step(workflow, step_id):
    return next((s for s in workflow["steps"] if s["id"] == step_id), None)


def _ready(workflow, step):
    done = {s["id"] for s in workflow["steps"] if s["state"] == "completed"}
    return step["state"] == "pending" and all(d in done for d in step["depends_on"])


def _dependents(workflow, step_id):
    found, frontier = set(), {step_id}
    while frontier:
        nxt = {s["id"] for s in workflow["steps"] if set(s["depends_on"]) & frontier} - found
        found |= nxt
        frontier = nxt
    return found


def _event(workflow, step, event):
    topic = f"workflow.{workflow['workflow_id']}.steps"
    payload = {"event": event, "workflow_id": workflow["workflow_id"], "step_id": step["id"] if step else None,
               "step_state": step["state"] if step else None, "workflow_state": workflow["state"]}
    # Internal format (for tests and local coordination)
    ab.notify(topic, payload)
    # External format (for other agents via message bus skill)
    try:
        rt.dispatch("agent_message_bus", {"operation": "publish", "topic": topic, "payload": payload}, actor=ab.actor())
    except Exception:
        pass  # best-effort, never fails the action


def _settle(workflow):
    """Apply failure policy, detect stalls and finish the workflow when nothing is left.
    Returns compensation steps to run (only when on_failure=compensate just triggered)."""
    at = ab.now()
    for s in workflow["steps"]:
        if s["state"] == "running" and (s["claimed_at"] or s["started_at"] or at) + 2 * s["timeout_sec"] < at:
            s.update(state="failed", error="stalled: no result within 2x timeout_sec", completed_at=at)
    failed = [s for s in workflow["steps"] if s["state"] == "failed"]
    if failed and workflow["on_failure"] == "continue":
        for f in failed:
            for dep in _dependents(workflow, f["id"]):
                s = _step(workflow, dep)
                if s["state"] == "pending":
                    s.update(state="skipped", error=f"dependency {f['id']} failed")
    elif failed:
        for s in workflow["steps"]:
            if s["state"] == "pending":
                s.update(state="skipped", error="workflow stopped after a failure")
    if all(s["state"] in ("completed", "failed", "skipped") for s in workflow["steps"]):
        workflow.update(state="failed" if failed else "completed", completed_at=at)
        _event(workflow, None, f"workflow_{workflow['state']}")
        if failed and workflow["on_failure"] == "compensate" and not workflow["compensation_log"]:
            return list(reversed(workflow["compensation_steps"]))
    return []


def _advance(workflow_id):
    """Run ready skill steps until the workflow finishes, waits on an agent, or the budget runs out."""
    rt, deadline, path = _runtime(), time.monotonic() + ADVANCE_BUDGET_SEC, _path(workflow_id)
    while time.monotonic() < deadline:
        with tc.file_lock(path):
            workflow = ab.load(path, {})
            if workflow.get("state") != "running":
                return workflow
            compensate = _settle(workflow)
            step = next((s for s in workflow["steps"] if s["skill"] and _ready(workflow, s)), None)
            if step:
                try:
                    payload = _render(step["payload"], workflow)
                except KeyError as e:
                    step.update(state="failed", error=str(e).strip("'\""), completed_at=ab.now())
                    ab.save(path, workflow)
                    continue
                step.update(state="running", started_at=ab.now(), attempts=step["attempts"] + 1)
                _event(workflow, step, "step_started")
            ab.save(path, workflow)
        if compensate:
            _run_compensation(workflow_id, compensate)
            return ab.load(path, {})
        if not step:
            return workflow
        result = rt.dispatch(step["skill"], payload, actor=ab.actor())    # no lock held here
        _record(workflow_id, step["id"], result, rt.is_read_only(step["skill"], payload))
    return ab.load(path, {})


def _record(workflow_id, step_id, result, read_only):
    path = _path(workflow_id)
    with tc.file_lock(path):
        workflow = ab.load(path, {})
        step = _step(workflow, step_id)
        if step is None or step["state"] != "running":     # cancelled meanwhile
            return
        policy, code = step["retry_policy"], result.get("error_code")
        if result.get("status") == "ok":
            output = {k: v for k, v in result.items() if k not in ("status", "_meta")}
            if ab.json_size(output) > MAX_OUTPUT_BYTES:
                output = {"truncated": True, "note": f"step output exceeded {MAX_OUTPUT_BYTES} bytes"}
            step.update(state="completed", output=output, error=None, completed_at=ab.now())
        elif read_only and code in policy["retry_on"] and step["attempts"] < policy["max_attempts"]:
            step.update(state="pending", error=f"attempt {step['attempts']} failed ({code}); retrying")
        else:
            note = "" if read_only or policy["max_attempts"] == 1 else " (not retried: the call isn't read-only)"
            step.update(state="failed", error=f"{code}: {result.get('message', 'failed')}{note}",
                        completed_at=ab.now())
        _event(workflow, step, f"step_{step['state']}")
        ab.save(path, workflow)
    if step["state"] == "pending":
        time.sleep(policy["backoff_sec"])


def _run_compensation(workflow_id, steps):
    rt, log = _runtime(), []
    for step in steps:
        result = rt.dispatch(step["skill"], step["payload"], actor=ab.actor())
        log.append({"id": step["id"], "ok": result.get("status") == "ok",
                    "error": None if result.get("status") == "ok" else result.get("message")})
    path = _path(workflow_id)
    with tc.file_lock(path):
        workflow = ab.load(path, {})
        workflow["compensation_log"] = log
        ab.save(path, workflow)


# ---------------------------------------------------------------- operations

def _summary(workflow):
    steps = workflow["steps"]
    done = sum(s["state"] in ("completed", "failed", "skipped") for s in steps)
    waiting = [s["id"] for s in steps if s["agent_id"] and (_ready(workflow, s) or s["state"] == "running")]
    return {"workflow_id": workflow["workflow_id"], "name": workflow["name"], "version": workflow["version"],
            "owner": workflow["owner"], "workflow_status": workflow["state"],
            "created_at": workflow["created_at"], "started_at": workflow["started_at"],
            "completed_at": workflow["completed_at"],
            "progress": {"done": done, "total": len(steps),
                         "completed": sum(s["state"] == "completed" for s in steps),
                         "failed": [s["id"] for s in steps if s["state"] == "failed"],
                         "waiting_on_agents": waiting}}


def _change(workflow_id, fn):
    """Lock, load, apply fn(workflow) -> error message or None, save."""
    path = _path(workflow_id)
    with tc.file_lock(path):
        workflow = ab.load(path, {})
        if not workflow:
            return None, f"workflow {workflow_id!r} not found"
        error = fn(workflow)
        if error:
            return None, error
        ab.save(path, workflow)
        return workflow, None


def run(req):
    op = req.get("operation")
    if op not in OPS:
        return _fail(f"unknown operation {op!r}; use {', '.join(OPS)}")
    try:
        return _run(op, req)
    except tc.LockTimeout as e:
        return tc.err(tc.ERR_TIMEOUT, f"{e}; retry")


def _run(op, req):
    if op == "create":
        return _create(req)
    if op == "list":
        flt = req.get("filter") or {}
        rows = [_summary(w) for p in sorted(ab.store_dir(SELF).glob("*.json")) if (w := ab.load(p, {}))]
        rows = [r for r in rows if (not flt.get("status") or r["workflow_status"] == flt["status"])
                and (not flt.get("name") or flt["name"] in r["name"])]
        return tc.ok(workflows=sorted(rows, key=lambda r: r["created_at"], reverse=True))

    workflow_id = req.get("workflow_id")
    if not isinstance(workflow_id, str) or not ID.match(workflow_id):
        return _fail("workflow_id must match [a-z][a-z0-9._-]{0,63}")
    workflow = ab.load(_path(workflow_id), {})
    if not workflow:
        return _fail(f"workflow {workflow_id!r} not found")

    if op == "status":
        return tc.ok(**_summary(workflow))
    if op == "get_log":
        return tc.ok(**_summary(workflow), steps=workflow["steps"], compensation_log=workflow["compensation_log"])

    advance = op in ("start", "resume", "advance", "retry_step", "complete_step")
    if op == "start":
        def fn(w):
            if w["state"] != "created":
                return f"only a created workflow can start (it is {w['state']})"
            missing = sorted({s["agent_id"] for s in w["steps"] if s["agent_id"]
                              and not ab.live_agent(s["agent_id"])})
            if missing:
                return f"agents not registered (agent_session_registry): {', '.join(missing)}"
            w.update(state="running", started_at=ab.now())
            if req.get("input") is not None:
                w["input"] = req["input"]
    elif op == "pause":
        def fn(w):
            if w["state"] != "running":
                return f"only a running workflow can pause (it is {w['state']})"
            w["state"] = "paused"
    elif op == "resume":
        def fn(w):
            if w["state"] != "paused":
                return f"only a paused workflow can resume (it is {w['state']})"
            w["state"] = "running"
    elif op == "advance":
        def fn(w):
            if w["state"] != "running":
                return f"only a running workflow can advance (it is {w['state']})"
    elif op == "cancel":
        def fn(w):
            if w["state"] in TERMINAL:
                return f"workflow is already {w['state']}"
            for s in w["steps"]:
                if s["state"] in ("pending", "running"):
                    s.update(state="skipped", error="workflow cancelled")
            w.update(state="cancelled", completed_at=ab.now())
    elif op == "retry_step":
        def fn(w):
            step = _step(w, req.get("step_id"))
            if step is None or step["state"] != "failed":
                return f"step {req.get('step_id')!r} isn't a failed step of this workflow"
            if w["state"] not in ("running", "failed"):
                return f"can't retry a step of a {w['state']} workflow"
            for sid in {step["id"]} | _dependents(w, step["id"]):
                s = _step(w, sid)
                if s["state"] in ("failed", "skipped"):
                    s.update(state="pending", error=None, attempts=0, completed_at=None, claimed_at=None)
            for s in w["steps"]:     # steps skipped because the workflow stopped get another chance
                if s["state"] == "skipped" and s["error"] == "workflow stopped after a failure":
                    s.update(state="pending", error=None)
            w.update(state="running", completed_at=None)
    elif op in ("claim_step", "complete_step"):
        agent_id = req.get("agent_id")

        def fn(w):
            step = _step(w, req.get("step_id"))
            if step is None or not step["agent_id"]:
                return f"step {req.get('step_id')!r} isn't an agent step of this workflow"
            if step["agent_id"] != agent_id:
                return f"step {step['id']} is assigned to {step['agent_id']}, not {agent_id!r}"
            if w["state"] != "running":
                return f"workflow is {w['state']}"
            if op == "claim_step":
                if not _ready(w, step):
                    return f"step {step['id']} isn't ready (state {step['state']}, waits on {step['depends_on']})"
                if not ab.live_agent(agent_id):
                    return f"agent {agent_id} isn't registered (or has expired) in agent_session_registry"
                step.update(state="running", claimed_at=ab.now(), started_at=ab.now(),
                            attempts=step["attempts"] + 1)
            else:
                if step["state"] != "running":
                    return f"step {step['id']} hasn't been claimed (state {step['state']})"
                if req.get("error"):
                    step.update(state="failed", error=str(req["error"])[:2000], completed_at=ab.now())
                else:
                    output = req.get("output")
                    if ab.json_size(output) > MAX_OUTPUT_BYTES:
                        return f"output exceeds {MAX_OUTPUT_BYTES} bytes"
                    step.update(state="completed", output=output, completed_at=ab.now())
            _event(w, step, f"step_{step['state']}")

    workflow, error = _change(workflow_id, fn)
    if error:
        return _fail(error)
    if advance:
        workflow = _advance(workflow_id)
    return tc.ok(**_summary(workflow))


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))
