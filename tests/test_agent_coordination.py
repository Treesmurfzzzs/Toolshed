"""agent_session_registry, agent_workflow_coordinator and the agent_bus storage they share."""
import json
import os
import shutil
import threading
import unittest
from pathlib import Path
from unittest import mock

import _support as s

rt, tc = s.rt, s.tc
reg = s.script("agent_session_registry")
wf = s.script("agent_workflow_coordinator")
ab = reg.ab     # the agent_bus module the scripts share


class Clock:
    def __init__(self, t=1_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


class AgentCase(unittest.TestCase):
    """Fresh stores, a controllable clock, and a dispatching actor who is allowed to run skills."""

    def setUp(self):
        shutil.rmtree(s.ROOT / "state" / "stores", ignore_errors=True)
        s.reset_logs()
        self.clock = Clock()
        for patcher in (mock.patch.object(ab, "now", self.clock),
                        mock.patch.dict(os.environ, {"TOOLSHED_ACTOR": s.ACTOR})):
            patcher.start()
            self.addCleanup(patcher.stop)

    def ok(self, module, **req):
        result = module.run(req)
        self.assertEqual(result["status"], "ok", result)
        return result

    def refused(self, module, **req):
        result = module.run(req)
        self.assertEqual(result["status"], "error", result)
        self.assertIn(result["error_code"], {tc.ERR_INVALID_INPUT, tc.ERR_TIMEOUT})
        return result["message"]

    def bus(self, topic):
        return ab.load(ab.topic_path(topic), {}).get("messages", [])


class SessionRegistry(AgentCase):
    def test_register_get_list(self):
        self.ok(reg, operation="register", agent_id="claude-1", agent_type="claude_code",
                capabilities=["terminal_exec"], metadata={"project": "toolshed"})
        got = self.ok(reg, operation="get", agent_id="claude-1")
        self.assertEqual((got["agent_status"], got["capabilities"], got["registered_by"]),
                         ("idle", ["terminal_exec"], s.ACTOR))
        self.ok(reg, operation="register", agent_id="opencode-main", agent_type="opencode")
        listed = self.ok(reg, operation="list", filter={"capability": "terminal_exec"})["agents"]
        self.assertEqual([a["agent_id"] for a in listed], ["claude-1"])

    def test_results_never_overwrite_the_envelope(self):
        self.ok(reg, operation="register", agent_id="a", agent_type="custom")
        self.ok(reg, operation="update_status", agent_id="a", status="busy")
        self.assertEqual(reg.run({"operation": "get", "agent_id": "a"})["status"], "ok")

    def test_expiry_is_lazy_and_heartbeat_revives(self):
        self.ok(reg, operation="register", agent_id="a", agent_type="custom", ttl_sec=60)
        self.clock.t += 61
        self.assertEqual(self.ok(reg, operation="get", agent_id="a")["agent_status"], "offline")
        self.assertIn("expired", self.refused(reg, operation="update_status", agent_id="a", status="busy"))
        self.assertEqual(self.ok(reg, operation="heartbeat", agent_id="a")["agent_status"], "idle")
        self.clock.t += 61 + reg.PURGE_AFTER_SEC
        self.ok(reg, operation="register", agent_id="b", agent_type="custom")   # any write purges
        self.assertIn("not registered", self.refused(reg, operation="get", agent_id="a"))

    def test_type_conflict_only_while_alive(self):
        self.ok(reg, operation="register", agent_id="a", agent_type="opencode", ttl_sec=60)
        self.assertIn("already registered", self.refused(reg, operation="register", agent_id="a",
                                                         agent_type="claude_code"))
        self.clock.t += 61
        self.ok(reg, operation="register", agent_id="a", agent_type="claude_code")

    def test_validation(self):
        for req in ({"operation": "register", "agent_id": "Bad_ID", "agent_type": "custom"},
                    {"operation": "register", "agent_id": "a", "agent_type": "robot"},
                    {"operation": "register", "agent_id": "a", "agent_type": "custom", "capabilities": "x"},
                    {"operation": "register", "agent_id": "a", "agent_type": "custom",
                     "metadata": {"x": "y" * 20000}},
                    {"operation": "update_status", "agent_id": "a", "status": "asleep"},
                    {"operation": "heartbeat", "agent_id": "ghost"},
                    {"operation": "fly"}):
            with self.subTest(req=req):
                self.refused(reg, **req)

    def test_lifecycle_events_on_the_bus(self):
        self.ok(reg, operation="register", agent_id="a", agent_type="custom")
        self.ok(reg, operation="deregister", agent_id="a")
        self.assertEqual([m["payload"]["event"] for m in self.bus("agent.lifecycle")],
                         ["agent.online", "agent.offline"])

    def test_concurrent_heartbeats_lose_nothing(self):
        for i in range(8):
            self.ok(reg, operation="register", agent_id=f"a{i}", agent_type="custom")
        self.clock.t += 10
        threads = [threading.Thread(target=reg.run, args=({"operation": "update_status", "agent_id": f"a{i}",
                                                           "status": "busy"},)) for i in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        agents = self.ok(reg, operation="list")["agents"]
        self.assertEqual({a["agent_status"] for a in agents}, {"busy"})


def steps(*items):
    return {"name": "test", "steps": list(items)}


class WorkflowDefinition(AgentCase):
    def test_rejects_bad_definitions(self):
        cases = {
            "cycle": steps({"id": "a", "skill": "system_profile", "depends_on": ["b"]},
                           {"id": "b", "skill": "system_profile", "depends_on": ["a"]}),
            "unknown dep": steps({"id": "a", "skill": "system_profile", "depends_on": ["zz"]}),
            "duplicate": steps({"id": "a", "skill": "system_profile"}, {"id": "a", "skill": "system_profile"}),
            "both kinds": steps({"id": "a", "skill": "system_profile", "agent_id": "x"}),
            "neither": steps({"id": "a"}),
            "unknown skill": steps({"id": "a", "skill": "rm_everything"}),
            "recursion": steps({"id": "a", "skill": "agent_workflow_coordinator"}),
            "agent compensation": {**steps({"id": "a", "skill": "system_profile"}),
                                   "compensation_steps": [{"id": "c", "agent_id": "x"}]},
        }
        for name, definition in cases.items():
            with self.subTest(case=name):
                self.refused(wf, operation="create", workflow_id="w", definition=definition)
        self.assertIn("not found", self.refused(wf, operation="status", workflow_id="w"))

    def test_duplicate_id_and_quota(self):
        self.ok(wf, operation="create", workflow_id="w0", definition=steps({"id": "a", "skill": "system_profile"}))
        self.assertIn("already exists", self.refused(wf, operation="create", workflow_id="w0",
                                                      definition=steps({"id": "a", "skill": "system_profile"})))
        for i in range(1, wf.MAX_ACTIVE_PER_ACTOR):
            self.ok(wf, operation="create", workflow_id=f"w{i}", definition=steps({"id": "a", "skill": "system_profile"}))
        self.assertIn("active workflows", self.refused(wf, operation="create", workflow_id="wx",
                                                        definition=steps({"id": "a", "skill": "system_profile"})))


class Recorder:
    """Stands in for rt.dispatch inside the coordinator: scripted results, recorded calls."""

    def __init__(self, results=None):
        self.calls, self.results = [], results or {}

    def __call__(self, skill, payload, actor=None, untrusted=False):
        self.calls.append((skill, payload, actor))
        result = self.results.get(skill, tc.ok(echo=payload))
        if isinstance(result, list):
            result = result.pop(0)
        return json.loads(json.dumps(result))


class WorkflowRun(AgentCase):
    def fake_dispatch(self, results=None):
        rec = Recorder(results)
        patcher = mock.patch.object(rt, "dispatch", rec)
        patcher.start()
        self.addCleanup(patcher.stop)
        return rec

    def create_and_start(self, definition, **start):
        self.ok(wf, operation="create", workflow_id="w", definition=definition, input={"who": "tree"})
        return self.ok(wf, operation="start", workflow_id="w", **start)

    def log(self):
        return {st["id"]: st for st in self.ok(wf, operation="get_log", workflow_id="w")["steps"]}

    def test_runs_in_dependency_order_with_templating(self):
        rec = self.fake_dispatch({"system_profile": tc.ok(profile={"hostname": "box"})})
        result = self.create_and_start(steps(
            {"id": "report", "skill": "shared_store", "depends_on": ["probe"],
             "payload": {"operation": "put", "key": "${input.who}", "value": "${steps.probe.output.profile}",
                         "note": "host ${steps.probe.output.profile.hostname} for ${workflow_id}"}},
            {"id": "probe", "skill": "system_profile"}))
        self.assertEqual(result["workflow_status"], "completed")
        self.assertEqual([c[0] for c in rec.calls], ["system_profile", "shared_store"])
        payload = rec.calls[1][1]
        self.assertEqual(payload["key"], "tree")
        self.assertEqual(payload["value"], {"hostname": "box"})      # whole-string reference keeps its type
        self.assertEqual(payload["note"], "host box for w")
        self.assertEqual({c[2] for c in rec.calls}, {s.ACTOR})        # steps run as the caller

    def test_bad_reference_fails_the_step_not_the_coordinator(self):
        self.fake_dispatch()
        result = self.create_and_start(steps({"id": "a", "skill": "system_profile",
                                              "payload": {"x": "${input.missing}"}}))
        self.assertEqual(result["workflow_status"], "failed")
        self.assertIn("missing", self.log()["a"]["error"])

    def test_stop_on_failure_skips_the_rest(self):
        self.fake_dispatch({"terminal_exec": tc.err(tc.ERR_PERMISSION_DENIED, "denied")})
        result = self.create_and_start(steps({"id": "a", "skill": "terminal_exec", "payload": {"command": "x"}},
                                             {"id": "b", "skill": "system_profile", "depends_on": ["a"]},
                                             {"id": "c", "skill": "system_profile"}))
        states = {k: v["state"] for k, v in self.log().items()}
        self.assertEqual(result["workflow_status"], "failed")
        self.assertEqual(states["a"], "failed")
        self.assertEqual(states["b"], "skipped")

    def test_continue_runs_independent_steps(self):
        self.fake_dispatch({"terminal_exec": tc.err(tc.ERR_INVALID_INPUT, "bad")})
        self.create_and_start({**steps({"id": "a", "skill": "terminal_exec", "payload": {"command": "x"}},
                                       {"id": "b", "skill": "system_profile", "depends_on": ["a"]},
                                       {"id": "c", "skill": "system_profile"}), "on_failure": "continue"})
        self.assertEqual({k: v["state"] for k, v in self.log().items()},
                         {"a": "failed", "b": "skipped", "c": "completed"})

    def test_compensation_runs_in_reverse(self):
        rec = self.fake_dispatch({"terminal_exec": tc.err(tc.ERR_INVALID_INPUT, "bad")})
        self.create_and_start({**steps({"id": "a", "skill": "system_profile"},
                                       {"id": "b", "skill": "terminal_exec", "depends_on": ["a"],
                                        "payload": {"command": "x"}}),
                               "on_failure": "compensate",
                               "compensation_steps": [{"id": "undo1", "skill": "shared_store", "payload": {"n": 1}},
                                                      {"id": "undo2", "skill": "shared_store", "payload": {"n": 2}}]})
        self.assertEqual([c[1].get("n") for c in rec.calls if c[0] == "shared_store"], [2, 1])
        log = self.ok(wf, operation="get_log", workflow_id="w")["compensation_log"]
        self.assertEqual([e["id"] for e in log], ["undo2", "undo1"])

    def test_retries_only_read_only_steps(self):
        timeout = tc.err(tc.ERR_TIMEOUT, "slow")
        policy = {"max_attempts": 3, "backoff_sec": 0}
        rec = self.fake_dispatch({"system_profile": [timeout, timeout, tc.ok(profile={})],
                                  "terminal_exec": [timeout, tc.ok()]})
        self.create_and_start({**steps({"id": "read", "skill": "system_profile", "retry_policy": policy},
                                       {"id": "write", "skill": "terminal_exec", "retry_policy": policy,
                                        "payload": {"command": "echo"}}), "on_failure": "continue"})
        log = self.log()
        self.assertEqual((log["read"]["state"], log["read"]["attempts"]), ("completed", 3))
        self.assertEqual((log["write"]["state"], log["write"]["attempts"]), ("failed", 1))
        self.assertIn("isn't read-only", log["write"]["error"])
        self.assertEqual([c[0] for c in rec.calls].count("terminal_exec"), 1)

    def test_retry_step_reruns_failed_and_dependents(self):
        self.fake_dispatch({"terminal_exec": [tc.err(tc.ERR_INVALID_INPUT, "bad"), tc.ok()]})
        self.create_and_start(steps({"id": "a", "skill": "terminal_exec", "payload": {"command": "x"}},
                                    {"id": "b", "skill": "system_profile", "depends_on": ["a"]}))
        result = self.ok(wf, operation="retry_step", workflow_id="w", step_id="a")
        self.assertEqual(result["workflow_status"], "completed")
        self.assertEqual({k: v["state"] for k, v in self.log().items()}, {"a": "completed", "b": "completed"})

    def test_pause_cancel_and_state_rules(self):
        self.fake_dispatch()
        self.ok(wf, operation="create", workflow_id="w", definition=steps({"id": "a", "agent_id": "opencode-main"}))
        self.assertIn("not registered", self.refused(wf, operation="start", workflow_id="w"))
        self.ok(reg, operation="register", agent_id="opencode-main", agent_type="opencode")
        self.ok(wf, operation="start", workflow_id="w")
        self.ok(wf, operation="pause", workflow_id="w")
        self.assertIn("paused", self.refused(wf, operation="claim_step", workflow_id="w", step_id="a",
                                             agent_id="opencode-main"))
        self.ok(wf, operation="resume", workflow_id="w")
        result = self.ok(wf, operation="cancel", workflow_id="w")
        self.assertEqual(result["workflow_status"], "cancelled")
        self.assertIn("already cancelled", self.refused(wf, operation="cancel", workflow_id="w"))


class AgentSteps(WorkflowRun):
    def test_agent_claims_and_completes_then_skills_continue(self):
        rec = self.fake_dispatch()
        self.ok(reg, operation="register", agent_id="opencode-main", agent_type="opencode")
        result = self.create_and_start(steps(
            {"id": "review", "agent_id": "opencode-main", "command": "review the diff"},
            {"id": "record", "skill": "shared_store", "depends_on": ["review"],
             "payload": {"verdict": "${steps.review.output.verdict}"}}))
        self.assertEqual(result["progress"]["waiting_on_agents"], ["review"])
        self.assertEqual(rec.calls, [])                                  # nothing runs for the agent
        self.assertIn("assigned to opencode-main",
                      self.refused(wf, operation="claim_step", workflow_id="w", step_id="review", agent_id="claude-1"))
        self.assertIn("hasn't been claimed", self.refused(wf, operation="complete_step", workflow_id="w",
                                                           step_id="review", agent_id="opencode-main"))
        self.ok(wf, operation="claim_step", workflow_id="w", step_id="review", agent_id="opencode-main")
        done = self.ok(wf, operation="complete_step", workflow_id="w", step_id="review", agent_id="opencode-main",
                       output={"verdict": "ship it"})
        self.assertEqual(done["workflow_status"], "completed")
        self.assertEqual(rec.calls[0][1], {"verdict": "ship it"})
        events = [m["payload"]["event"] for m in self.bus("workflow.w.steps")]
        self.assertIn("step_completed", events)
        self.assertEqual(events[-1], "workflow_completed")

    def test_stalled_agent_step_fails(self):
        self.fake_dispatch()
        self.ok(reg, operation="register", agent_id="opencode-main", agent_type="opencode", ttl_sec=3600)
        self.create_and_start(steps({"id": "a", "agent_id": "opencode-main", "timeout_sec": 10}))
        self.ok(wf, operation="claim_step", workflow_id="w", step_id="a", agent_id="opencode-main")
        self.clock.t += 21
        result = self.ok(wf, operation="advance", workflow_id="w")
        self.assertEqual(result["workflow_status"], "failed")
        self.assertIn("stalled", self.log()["a"]["error"])


class RealDispatch(AgentCase):
    """No fakes: the coordinator runs its steps through the real runtime, permission check included."""

    def test_steps_are_permission_checked_and_audited(self):
        self.ok(wf, operation="create", workflow_id="w", definition={**steps(
            {"id": "probe", "skill": "system_profile", "payload": {"fields": ["uptime"]}},
            {"id": "remote", "skill": "remote_shell", "payload": {"machine": "box-a", "command": "id"}}),
            "on_failure": "continue"})
        result = self.ok(wf, operation="start", workflow_id="w")
        log = {st["id"]: st for st in self.ok(wf, operation="get_log", workflow_id="w")["steps"]}
        self.assertEqual(log["probe"]["state"], "completed")
        self.assertGreater(log["probe"]["output"]["profile"]["uptime"]["seconds"], 0)
        self.assertEqual(log["remote"]["state"], "failed")                  # Tester has no remote role
        self.assertIn(tc.ERR_PERMISSION_DENIED, log["remote"]["error"])
        self.assertEqual(result["workflow_status"], "failed")
        audited = [(e["action"], e["outcome"]) for e in s.audit_entries() if "outcome" in e]
        self.assertIn(("remote_shell", tc.ERR_PERMISSION_DENIED), audited)


class RuntimeRetryRule(unittest.TestCase):
    def test_writes_of_agent_skills_are_never_retried(self):
        for skill, payload in (("agent_message_bus", {"operation": "publish"}),
                                ("agent_session_registry", {"operation": "register"}),
                                ("agent_knowledge_share", {"operation": "put"}),
                                ("agent_workflow_coordinator", {"operation": "start"})):
            with self.subTest(skill=skill):
                self.assertFalse(rt.is_read_only(skill, payload))
        for skill, payload in (("model_gateway", {"operation": "chat"}), ("model_gateway", {"operation": "embed"}),
                                ("source_manager", {"operation": "ingest_url"}), ("source_manager", {"operation": "chunk"}),
                                ("studio_producer", {"operation": "generate"}), ("environment_capture", {"operation": "restore"}),
                                ("agent_orchestrator", {"operation": "spawn_agent"}),
                                ("workspace_manager", {"operation": "create"}),
                                ("think_tank", {"operation": "create_session"}),
                                ("think_tank", {"operation": "propose_idea"}),
                                ("think_tank", {"operation": "critique_idea"}),
                                ("think_tank", {"operation": "refine_idea"}),
                                ("think_tank", {"operation": "validate_idea"}),
                                ("think_tank", {"operation": "deploy_idea"}),
                                ("think_tank", {"operation": "cast_vote"})):
            with self.subTest(skill=skill, payload=payload):      # paid API calls and writes
                self.assertFalse(rt.is_read_only(skill, payload))
        for skill, op in (("agent_message_bus", "history"), ("agent_knowledge_share", "search"),
                          ("agent_session_registry", "list"), ("agent_workflow_coordinator", "get_log"),
                          ("think_tank", "list_sessions"), ("think_tank", "list_ideas"),
                          ("think_tank", "get_idea"), ("think_tank", "get_review"),
                          ("think_tank", "get_deployment"), ("think_tank", "get_session"),
                          ("think_tank", "list_reviews"), ("think_tank", "get_review")):
            with self.subTest(skill=skill, op=op):
                self.assertTrue(rt.is_read_only(skill, {"operation": op}))


if __name__ == "__main__":
    unittest.main()
