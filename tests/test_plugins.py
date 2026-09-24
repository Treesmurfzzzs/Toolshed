"""plugins/: each function maps to the right skill + payload, validates before
dispatching, and turns failures into ToolshedError with a readable hint."""
import json
import unittest
from pathlib import Path
from unittest import mock

import _support as s

from plugins import ToolshedError, cluster_api, filesystem, hypervisor_api, remote_access, terminal

tc = s.tc


class Recorder:
    """Stands in for the runtime's _run_script: allow everything, record what ran."""

    def __init__(self, result):
        self.calls, self.result = [], result

    def __call__(self, script, payload, timeout=None, actor=None):
        name = Path(script).stem
        if name == "permission_guard":
            return tc.ok(decision="allow", reason="test")
        self.calls.append((name, payload))
        return json.loads(json.dumps(self.result))


class Mapping(unittest.TestCase):
    def run_with(self, result, fn, *args, **kwargs):
        rec = Recorder(result)
        with mock.patch.object(s.rt, "_run_script", rec):
            value = fn(*args, actor=s.ACTOR, **kwargs)
        return value, rec.calls

    def test_each_function_calls_its_skill(self):
        cases = [
            (terminal.exec, ("dir",), {}, {"stdout": "x"}, "terminal_exec", {"command": "dir"}),
            (terminal.background, ("ping x",), {}, {"pid": 7}, "process_manager",
             {"operation": "start", "target": "ping x"}),
            (terminal.kill, (7,), {}, {"state": "stopped"}, "process_manager",
             {"operation": "signal", "target": "7", "signal": "SIGTERM"}),
            (terminal.stream, ("top",), {"title": "watch"}, {}, "session_dispatch",
             {"command": "top", "intent": "watch", "explicit_request": "terminal"}),
            (filesystem.read, ("D:/a",), {}, {"data": "hi"}, "filesystem_ops", {"operation": "read", "path": "D:/a"}),
            (filesystem.read, ("/etc/hosts",), {"machine": "box-a"}, {"data": "hi"}, "remote_filesystem",
             {"machine": "box-a", "operation": "read", "path": "/etc/hosts"}),
            (remote_access.service, ("box-a", "demo", "restart"), {}, {"service_state": "running"},
             "remote_service_manager", {"machine": "box-a", "service": "demo", "action": "restart"}),
            (hypervisor_api.power, ("kvm-via", "web", "reboot"), {}, {"state": "rebooting"}, "vm_lifecycle",
             {"hypervisor": "kvm-via", "vm_name": "web", "operation": "reboot"}),
            (hypervisor_api.console_url, ("kvm-via", "web"), {}, {"connection_string": "vnc://h:1"},
             "vm_remote_access", {"hypervisor": "kvm-via", "vm_name": "web", "access_type": "vnc"}),
            (cluster_api.submit, ("k8s-via", "busybox", "echo hi"), {}, {"job_id": "j1"}, "cluster_job_dispatch",
             {"cluster": "k8s-via", "job_spec": {"image": "busybox", "command": "echo hi"}}),
            (cluster_api.sync, ("k8s-via", "log_level", "info"), {}, {"version": "3"}, "cluster_sync",
             {"cluster": "k8s-via", "config_key": "log_level", "value": "info"}),
        ]
        for fn, args, kwargs, result, skill, payload in cases:
            with self.subTest(fn=f"{fn.__module__}.{fn.__name__}"):
                _, calls = self.run_with(tc.ok(**result), fn, *args, **kwargs)
                self.assertEqual(calls, [(skill, payload)])

    def test_return_values_are_unwrapped(self):
        self.assertEqual(self.run_with(tc.ok(data="hi"), filesystem.read, "D:/a")[0], "hi")
        self.assertEqual(self.run_with(tc.ok(pid=7), terminal.background, "x")[0], 7)
        health = self.run_with(tc.ok(cluster_snapshot={"node_health": [], "job_status": []}, alerts=["a"]),
                               cluster_api.health, "k8s-via")[0]
        self.assertEqual(health["alerts"], ["a"])


class Validation(unittest.TestCase):
    def test_bad_arguments_never_reach_the_runtime(self):
        cases = [(terminal.exec, ("",)), (filesystem.read, (None,)), (remote_access.exec, ("box-a", "")),
                 (remote_access.service, ("box-a", "x", "reload")), (hypervisor_api.power, ("h", "vm", "suspend")),
                 (terminal.kill, (7, "SIGINT")), (cluster_api.nodes, ("c", "mdns"))]
        with mock.patch.object(s.rt, "dispatch") as dispatch:
            for fn, args in cases:
                with self.subTest(fn=fn.__name__, args=args):
                    with self.assertRaises(ToolshedError) as caught:
                        fn(*args)
                    self.assertEqual(caught.exception.code, tc.ERR_INVALID_INPUT)
        dispatch.assert_not_called()


class Errors(unittest.TestCase):
    def test_denial_reads_as_a_sentence_with_a_hint(self):
        with self.assertRaises(ToolshedError) as caught:
            terminal.exec("echo hi", actor="mallory")
        err = caught.exception
        self.assertEqual(err.code, tc.ERR_PERMISSION_DENIED)
        self.assertIn("permissions.yaml", str(err))
        self.assertEqual(err.meta["decision"], "deny")


class EndToEnd(unittest.TestCase):
    """Real dispatch, real permission check, real skill scripts."""

    def test_filesystem_round_trip_and_terminal(self):
        path = (s.SANDBOX / "plugin.txt").as_posix()
        self.assertEqual(filesystem.write(path, "via plugin \u2713", actor=s.ACTOR), len("via plugin \u2713".encode()))
        self.assertEqual(filesystem.read(path, actor=s.ACTOR), "via plugin \u2713")
        self.assertIn("plugin.txt", [e["name"] for e in filesystem.list(s.SANDBOX.as_posix(), actor=s.ACTOR)])
        filesystem.delete(path, actor=s.ACTOR)
        self.assertIn("plugin-ok", terminal.exec("echo plugin-ok", actor=s.ACTOR)["stdout"])

    def test_sandbox_escape_is_an_error(self):
        with self.assertRaises(ToolshedError) as caught:
            filesystem.read((s.OUTSIDE / "secret.txt").as_posix(), actor=s.ACTOR)
        self.assertEqual(caught.exception.code, tc.ERR_PERMISSION_DENIED)


if __name__ == "__main__":
    unittest.main()
