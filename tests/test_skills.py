"""Skill scripts: shared contract, plus the local skills that run without remote backends."""
import os
import unittest

import _support as s

tc = s.tc
SKILLS = s.rt.discover_skills()
ERROR_CODES = {tc.ERR_INVALID_INPUT, tc.ERR_PERMISSION_DENIED, tc.ERR_TIMEOUT, tc.ERR_NOT_IMPLEMENTED}


class Contract(unittest.TestCase):
    def test_every_script_is_a_cli_with_run(self):
        for name, info in SKILLS.items():
            with self.subTest(skill=name):
                text = info["script_path"].read_text(encoding="utf-8")
                self.assertIn("def run(req", text)
                self.assertIn('if __name__ == "__main__":', text)
                self.assertTrue(callable(s.script(name).run))

    def test_empty_request_is_a_clean_error(self):
        # system_profile legitimately succeeds on {}; filesystem_ops takes its config as arguments.
        for name in sorted(set(SKILLS) - {"system_profile", "filesystem_ops"}):
            with self.subTest(skill=name):
                result = s.script(name).run({})
                self.assertEqual(result["status"], "error", result)
                self.assertIn(result["error_code"], ERROR_CODES)

    def test_unconfigured_backends_are_refused_not_attempted(self):
        cases = {"remote_shell": {"machine": "nowhere", "command": "uptime"},
                 "hypervisor_manager": {"hypervisor": "nowhere", "operation": "list_vms"},
                 "cluster_node_discovery": {"cluster": "nowhere"}}
        for name, req in cases.items():
            with self.subTest(skill=name):
                self.assertEqual(s.script(name).run(req)["error_code"], tc.ERR_INVALID_INPUT)


class SystemProfile(unittest.TestCase):
    sp = s.script("system_profile")

    def test_all_fields(self):
        profile = self.sp.run({})["profile"]
        for field in ("cpu", "mem", "disk", "net", "uptime"):
            self.assertIn(field, profile)
        self.assertGreater(profile["uptime"]["seconds"], 0)

    @unittest.skipUnless(os.name == "nt" or os.path.exists("/proc/uptime"), "needs a stdlib uptime source")
    def test_uptime_without_psutil(self):
        s.block_module(self, "psutil")
        self.assertGreater(self.sp.run({"fields": ["uptime"]})["profile"]["uptime"]["seconds"], 0)

    def test_unknown_field(self):
        self.assertEqual(self.sp.run({"fields": ["gpu"]})["error_code"], tc.ERR_INVALID_INPUT)


class FilesystemOps(unittest.TestCase):
    fs = s.script("filesystem_ops")

    def setUp(self):
        self.roots, self.max_mb = self.fs.load_config()
        self.dir = s.SANDBOX / f"fs-{self._testMethodName}"
        self.dir.mkdir(exist_ok=True)

    def run_op(self, **req):
        return self.fs.run(req, self.roots, self.max_mb)

    def test_config_comes_from_local_yaml(self):
        self.assertEqual(self.roots, [str(s.SANDBOX)])
        self.assertEqual(self.max_mb, 1)

    def test_write_read_list_stat_delete(self):
        path = str(self.dir / "a.txt")
        self.assertEqual(self.run_op(operation="write", path=path, content="hello")["bytes_affected"], 5)
        self.assertEqual(self.run_op(operation="read", path=path)["data"], "hello")
        self.assertEqual([e["name"] for e in self.run_op(operation="list", path=str(self.dir))["data"]], ["a.txt"])
        self.assertFalse(self.run_op(operation="stat", path=path)["data"]["is_dir"])
        self.assertEqual(self.run_op(operation="delete", path=path)["status"], "ok")
        self.assertFalse((self.dir / "a.txt").exists())

    def test_escapes_are_refused(self):
        for path in (str(s.OUTSIDE / "secret.txt"), str(self.dir / ".." / ".." / "outside" / "secret.txt"),
                     str(s.SANDBOX) + "2"):
            for op in ("read", "write", "delete"):
                with self.subTest(path=path, op=op):
                    result = self.run_op(operation=op, path=path, content="x")
                    self.assertEqual(result["error_code"], tc.ERR_PERMISSION_DENIED)
        self.assertTrue((s.OUTSIDE / "secret.txt").exists())

    def test_non_empty_dir_needs_recursive(self):
        (self.dir / "sub").mkdir()
        (self.dir / "sub" / "f").write_text("x")
        self.assertEqual(self.run_op(operation="delete", path=str(self.dir / "sub"))["error_code"],
                         tc.ERR_INVALID_INPUT)
        self.assertEqual(self.run_op(operation="delete", path=str(self.dir / "sub"), recursive=True)["status"], "ok")

    def test_size_cap(self):
        result = self.run_op(operation="write", path=str(self.dir / "big"), content="x" * (1024 * 1024 + 1))
        self.assertEqual(result["error_code"], tc.ERR_INVALID_INPUT)

    def test_unicode_round_trip(self):
        path = str(self.dir / "u.txt")
        self.assertEqual(self.run_op(operation="write", path=path, content="tick ✓ café")["status"], "ok")
        self.assertEqual(self.run_op(operation="read", path=path)["data"], "tick ✓ café")


    def test_non_utf8_file_is_a_clean_error(self):
        (self.dir / "bin").write_bytes(b"\xff\xfe\x00bad")
        self.assertEqual(self.run_op(operation="read", path=str(self.dir / "bin"))["error_code"],
                         tc.ERR_INVALID_INPUT)

    def test_config_without_pyyaml(self):
        s.block_module(self, "yaml")
        self.assertEqual(self.fs.load_config(), (self.roots, self.max_mb))


class TerminalExec(unittest.TestCase):
    te = s.script("terminal_exec")

    def test_runs_a_command(self):
        result = self.te.run({"command": "echo toolshed-ok"})
        self.assertEqual(result["exit_code"], 0, result)
        self.assertIn("toolshed-ok", result["stdout"])

    def test_denylist(self):
        self.assertEqual(self.te.run({"command": "rm -rf /"})["error_code"], tc.ERR_PERMISSION_DENIED)

    def test_timeout_cap(self):
        self.assertEqual(self.te.run({"command": "echo", "timeout_sec": 31})["error_code"], tc.ERR_INVALID_INPUT)


class SandboxExec(unittest.TestCase):
    se = s.script("sandbox_exec")

    def test_timeout_required_and_capped(self):
        self.assertEqual(self.se.run({"command": "echo"})["error_code"], tc.ERR_INVALID_INPUT)
        self.assertEqual(self.se.run({"command": "echo", "timeout_sec": 301})["error_code"], tc.ERR_INVALID_INPUT)


class AuditLogger(unittest.TestCase):
    al = s.script("audit_logger")

    def test_log_then_query(self):
        s.reset_logs()
        self.assertEqual(self.al.run({"operation": "log", "entry": {"actor": "x", "machine": "m"}})["status"], "ok")
        entries = self.al.run({"operation": "query", "filter": {"actor": "x"}})["entries"]
        self.assertEqual([e["machine"] for e in entries], ["m"])


class SharedStore(unittest.TestCase):
    ss = s.script("shared_store")

    def test_put_get_list_drop(self):
        base = {"namespace": "tests", "key": "k"}
        self.assertEqual(self.ss.run({**base, "operation": "put", "value": {"n": 1}, "by": "t"})["status"], "ok")
        got = self.ss.run({**base, "operation": "get"})
        self.assertEqual((got["value"], got["by"]), ({"n": 1}, "t"))
        self.assertEqual([e["key"] for e in self.ss.run({"operation": "list", "namespace": "tests"})["entries"]], ["k"])
        self.assertEqual(self.ss.run({**base, "operation": "drop"})["status"], "ok")
        self.assertEqual(self.ss.run({**base, "operation": "get"})["error_code"], tc.ERR_INVALID_INPUT)

    def test_namespace_cannot_be_a_path(self):
        for ns in ("../escape", "a/b", "a\\b", "x" * 65):
            with self.subTest(ns=ns):
                self.assertEqual(self.ss.run({"operation": "list", "namespace": ns})["error_code"],
                                 tc.ERR_INVALID_INPUT)


if __name__ == "__main__":
    unittest.main()
