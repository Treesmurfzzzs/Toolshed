"""agents/runtime/toolshed_runtime.py: registry, dispatch flow, routing, retries, records."""
import json
import threading
import unittest
from pathlib import Path
from unittest import mock

import _support as s

rt, tc = s.rt, s.tc
EXPECTED_SKILLS = 29


class Registry(unittest.TestCase):
    skills = rt.discover_skills()

    def test_every_skill_is_complete(self):
        self.assertEqual(len(self.skills), EXPECTED_SKILLS)
        for name, info in self.skills.items():
            with self.subTest(skill=name):
                self.assertTrue(info["script_path"].is_file())
                self.assertIn(info["agent"], rt.AGENTS)
                self.assertEqual(info["category"], info["md_path"].parent.name)
                self.assertTrue(info["purpose"])
                self.assertIsInstance(rt.example_payload(info), dict)

    def test_tables_only_name_real_skills(self):
        import claude_code_deploy as deploy
        self.assertLessEqual(set(rt.EXAMPLES), set(self.skills))
        self.assertLessEqual(rt.READ_ONLY_SKILLS, set(self.skills))
        self.assertEqual(set(deploy.WHEN), set(self.skills))

    def test_filesystem_example_points_at_the_sandbox(self):
        self.assertEqual(rt.example_payload(self.skills["filesystem_ops"])["path"], s.SANDBOX.as_posix())

    def test_target_examples_come_from_config(self):
        self.assertEqual(rt.example_payload(self.skills["remote_shell"])["machine"], "box-a")
        self.assertEqual(rt.example_payload(self.skills["hypervisor_manager"])["hypervisor"], "kvm-local")

    def test_contract_params(self):
        params = {n: req for n, _, req in rt.contract_params(self.skills["filesystem_ops"])}
        self.assertTrue(params["operation"])
        self.assertTrue(params["path"])


class FakeScripts:
    """Stands in for _run_script: records which skill ran with what payload."""

    def __init__(self, decision="allow", result=None):
        self.calls, self.decision = [], decision
        self.result = result or tc.ok(value=1)

    def __call__(self, script, payload, timeout=None, actor=None):
        name = Path(script).stem
        self.calls.append((name, payload))
        if name == "permission_guard":
            return tc.ok(decision=self.decision, reason="fake") if self.decision else tc.err("ERR_INTERNAL", "boom")
        return json.loads(json.dumps(self.result))

    def ran(self):
        return [n for n, _ in self.calls if n != "permission_guard"]


class Dispatch(unittest.TestCase):
    def setUp(self):
        s.reset_logs()

    def fake(self, **kw):
        fake = FakeScripts(**kw)
        for target, value in ((rt, "_run_script"), (rt.time, "sleep")):
            patcher = mock.patch.object(target, value, fake if value == "_run_script" else lambda _: None)
            patcher.start()
            self.addCleanup(patcher.stop)
        return fake

    def test_input_validation(self):
        self.assertEqual(rt.dispatch("no_such_skill", {})["error_code"], tc.ERR_INVALID_INPUT)
        self.assertEqual(rt.dispatch("system_profile", ["x"])["error_code"], tc.ERR_INVALID_INPUT)

    def test_denied_skill_never_runs(self):
        fake = self.fake(decision="deny")
        result = rt.dispatch("terminal_exec", {"command": "echo hi"}, actor="mallory")
        self.assertEqual(result["error_code"], tc.ERR_PERMISSION_DENIED)
        self.assertEqual(result["_meta"]["decision"], "deny")
        self.assertEqual(fake.ran(), [])

    def test_guard_failure_fails_closed(self):
        fake = self.fake(decision=None)
        self.assertEqual(rt.dispatch("system_profile", {}, actor=s.ACTOR)["error_code"], tc.ERR_PERMISSION_DENIED)
        self.assertEqual(fake.ran(), [])

    def test_target_is_passed_to_the_guard(self):
        fake = self.fake()
        rt.dispatch("remote_monitor", {"machine": "box-a", "mode": "metrics"}, actor=s.INFRA_ACTOR)
        self.assertEqual(fake.calls[0], ("permission_guard",
                                         {"actor": s.INFRA_ACTOR, "action": "remote_monitor", "target": "box-a"}))

    def test_untrusted_shell_goes_to_restricted_exec_without_docker(self):
        fake = self.fake()
        with mock.patch.object(rt, "docker_usable", return_value=False):
            result = rt.dispatch("terminal_exec", {"command": "ls", "timeout_sec": 999}, actor=s.ACTOR, untrusted=True)
        self.assertEqual(fake.ran(), ["restricted_exec"])
        self.assertEqual(result["_meta"]["routed_via"], "restricted_exec")
        self.assertEqual(fake.calls[-1][1]["timeout_sec"], 120)

    def test_untrusted_shell_goes_to_sandbox_exec_with_docker(self):
        fake = self.fake()
        with mock.patch.object(rt, "docker_usable", return_value=True):
            rt.dispatch("terminal_exec", {"command": "ls"}, actor=s.ACTOR, untrusted=True)
        self.assertEqual(fake.ran(), ["sandbox_exec"])

    def test_retries_only_read_only_calls(self):
        cases = (("system_profile", {}, 3),
                 ("filesystem_ops", {"operation": "read", "path": "x"}, 3),
                 ("filesystem_ops", {"operation": "write", "path": "x", "content": ""}, 1),
                 ("terminal_exec", {"command": "echo"}, 1),
                 ("process_manager", {"operation": "start", "command": "x"}, 1))
        for skill, payload, attempts in cases:
            with self.subTest(skill=skill, payload=payload):
                fake = FakeScripts(result=tc.err(tc.ERR_TIMEOUT, "slow"))
                with mock.patch.object(rt, "_run_script", fake), mock.patch.object(rt.time, "sleep"):
                    result = rt.dispatch(skill, payload, actor=s.ACTOR)
                self.assertEqual(len(fake.ran()), attempts)
                self.assertEqual(result["_meta"]["attempts"], attempts)

    def test_non_transient_errors_are_not_retried(self):
        fake = self.fake(result=tc.err(tc.ERR_NOT_IMPLEMENTED, "no"))
        result = rt.dispatch("system_profile", {}, actor=s.ACTOR)
        self.assertEqual(len(fake.ran()), 1)
        self.assertEqual(result["_meta"]["escalated_to"], "safety_agent")

    def test_invalid_input_is_not_escalated(self):
        self.fake(result=tc.err(tc.ERR_INVALID_INPUT, "bad"))
        self.assertNotIn("escalated_to", rt.dispatch("system_profile", {}, actor=s.ACTOR)["_meta"])

    def test_every_dispatch_is_audited_and_evented(self):
        self.fake(decision="deny")
        rt.dispatch("system_profile", {}, actor="mallory")
        self.fake()
        rt.dispatch("system_profile", {}, actor=s.ACTOR)
        self.assertEqual([(e["actor"], e["outcome"]) for e in s.audit_entries()],
                         [("mallory", tc.ERR_PERMISSION_DENIED), (s.ACTOR, "ok")])
        self.assertEqual([e["event"] for e in s.events()],
                         ["dispatch.requested", "dispatch.completed"] * 2)

    def test_end_to_end_allow(self):
        result = rt.dispatch("system_profile", {"fields": ["uptime"]}, actor=s.ACTOR)
        self.assertEqual(result["status"], "ok", result)
        self.assertGreater(result["profile"]["uptime"]["seconds"], 0)
        self.assertEqual(result["_meta"]["decision"], "allow")

    def test_end_to_end_deny(self):
        result = rt.dispatch("system_profile", {}, actor="mallory")
        self.assertEqual(result["error_code"], tc.ERR_PERMISSION_DENIED)


class StateRegistry(unittest.TestCase):
    path = s.ROOT / "logs" / "state_registry.json"

    def setUp(self):
        s.reset_logs()

    def test_records_only_successful_state_changes(self):
        rt._update_registry("process_manager", {}, tc.ok(pid=42, state="running"))
        rt._update_registry("process_manager", {}, tc.err(tc.ERR_TIMEOUT, "x"))
        rt._update_registry("system_profile", {}, tc.ok())
        registry = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(list(registry), ["process:42"])
        self.assertEqual(registry["process:42"]["state"], "running")

    def test_concurrent_updates_are_not_lost(self):
        threads = [threading.Thread(target=rt._update_registry,
                                    args=("process_manager", {}, tc.ok(pid=i, state="running")))
                   for i in range(1, 31)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(json.loads(self.path.read_text(encoding="utf-8"))), 30)


class Environment(unittest.TestCase):
    def report(self):
        return {c["key"]: c for c in rt.environment_report()}

    def test_baseline_is_healthy(self):
        report = self.report()
        self.assertTrue(report["sandbox"]["ok"])
        self.assertTrue(report["pyyaml"]["ok"])

    def test_missing_sandbox_is_reported_and_fixed(self):
        missing = s.TMP / "not-yet" / "sandbox"
        s.set_config(self, "local.yaml", f"local:\n  sandbox_roots:\n    - {missing.as_posix()}\n")
        sandbox = self.report()["sandbox"]
        self.assertFalse(sandbox["ok"])
        self.assertIn("--fix", sandbox["detail"])
        self.assertEqual(rt.fix_environment(), [str(missing)])
        self.assertTrue(missing.is_dir())
        self.assertTrue(self.report()["sandbox"]["ok"])
        self.assertEqual(rt.fix_environment(), [])

    def test_roles_unreadable_without_pyyaml(self):
        s.block_module(self, "yaml")
        self.assertIsNone(rt.actor_roles(s.ACTOR))

    def test_actor_roles(self):
        self.assertEqual(rt.actor_roles(s.ACTOR.lower()), ["local-operator"])
        self.assertEqual(rt.actor_roles("mallory"), [])


if __name__ == "__main__":
    unittest.main()
