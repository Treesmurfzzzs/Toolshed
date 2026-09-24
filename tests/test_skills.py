"""Skill scripts: shared contract, plus the local skills that run without remote backends."""
import os
import unittest
from pathlib import Path
from unittest import mock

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


class ProcessManager(unittest.TestCase):
    pm = s.script("process_manager")
    sleeper = f'"{s.sys.executable}" -c "import time; time.sleep(60)"'

    def start(self):
        result = self.pm.run({"operation": "start", "target": self.sleeper})
        self.assertEqual(result["status"], "ok", result)
        self.addCleanup(self.pm.run, {"operation": "stop", "target": str(result["pid"]), "override": True})
        return result["pid"]

    def test_start_status_stop(self):
        pid = self.start()
        self.assertEqual(self.pm.run({"operation": "status", "target": str(pid)})["state"], "running")
        self.assertIn(pid, [p["pid"] for p in self.pm.run({"operation": "list"})["processes"]])
        self.assertEqual(self.pm.run({"operation": "stop", "target": str(pid)})["state"], "stopped")
        self.assertEqual(self.pm.run({"operation": "status", "target": str(pid)})["state"], "not_found")

    def test_unowned_processes_are_protected(self):
        result = self.pm.run({"operation": "stop", "target": str(os.getpid())})
        self.assertEqual(result["error_code"], tc.ERR_PERMISSION_DENIED)

    def test_status_of_a_dead_pid_is_safe(self):
        # on Windows os.kill(pid, 0) would send CTRL_C_EVENT; the probe must be read-only
        self.assertEqual(self.pm.run({"operation": "status", "target": "999999"})["state"], "not_found")

    @unittest.skipUnless(os.name == "nt", "Windows signal mapping")
    def test_windows_rejects_signals_it_cannot_send(self):
        pid = self.start()
        result = self.pm.run({"operation": "signal", "target": str(pid), "signal": "SIGINT"})
        self.assertEqual(result["error_code"], tc.ERR_NOT_IMPLEMENTED)

    def test_stop_kills_the_whole_tree(self):
        try:
            import psutil
        except ImportError:
            self.skipTest("psutil needed to find the child process")
        pid = self.start()
        deadline = s.time.time() + 10
        children = []
        while not children and s.time.time() < deadline:  # shell=True: the sleeper is a child of the shell
            children = [c.pid for c in psutil.Process(pid).children(recursive=True)]
            s.time.sleep(0.1)
        self.assertTrue(children, "no child process appeared")
        self.pm.run({"operation": "stop", "target": str(pid)})
        s.time.sleep(0.5)
        self.assertFalse([c for c in children if self.pm._pid_alive(c)])


class SandboxExec(unittest.TestCase):
    se = s.script("sandbox_exec")

    def test_timeout_required_and_capped(self):
        self.assertEqual(self.se.run({"command": "echo"})["error_code"], tc.ERR_INVALID_INPUT)
        self.assertEqual(self.se.run({"command": "echo", "timeout_sec": 301})["error_code"], tc.ERR_INVALID_INPUT)

    def test_no_docker_never_runs_on_the_host(self):
        with mock.patch.object(tc, "which", return_value=False), \
                mock.patch.object(self.se.subprocess, "run") as run:
            result = self.se.run({"command": "echo pwned", "timeout_sec": 10})
        self.assertEqual(result["error_code"], tc.ERR_NOT_IMPLEMENTED)
        run.assert_not_called()

    def test_docker_run_is_isolated(self):
        done = mock.Mock(returncode=0, stdout="ok\n", stderr="")
        with mock.patch.object(tc, "which", return_value=True), \
                mock.patch.object(tc, "run_cmd", return_value=("", "", 0)), \
                mock.patch.object(self.se.subprocess, "run", return_value=done) as run:
            result = self.se.run({"command": "echo hi", "timeout_sec": 10})
        args = run.call_args.args[0]
        self.assertEqual(result["resource_usage"], {"mode": "docker"})
        self.assertEqual(args[:4], ["docker", "run", "--rm", "--network=none"])
        self.assertEqual(args[-3:], ["sh", "-c", "echo hi"])
        self.assertNotIn("shell", run.call_args.kwargs)


class AppPackager(unittest.TestCase):
    """skip_build assembles a release from an existing dist/, so no PyInstaller run is needed."""
    ap = s.script("app_packager")

    def setUp(self):
        self.project = s.TMP / f"app-{self._testMethodName}"
        (self.project).mkdir(exist_ok=True)
        (self.project / "main.py").write_text("print('hi')\n", encoding="utf-8")
        (self.project / "README.md").write_text("readme", encoding="utf-8")

    def fake_build(self, out, name="Demo"):
        exe = out / "dist" / (f"{name}.exe" if os.name == "nt" else name)
        exe.parent.mkdir(parents=True, exist_ok=True)
        exe.write_bytes(b"MZ fake")

    def pack(self, **extra):
        return self.ap.run({"entry": str(self.project / "main.py"), "name": "Demo", "version": "1.2.3",
                            "skip_build": True, "extra_files": ["README.md", "missing.txt"], **extra})

    def test_explicit_out_dir(self):
        out = s.TMP / "builds" / "explicit"
        self.fake_build(out)
        result = self.pack(out_dir=str(out))
        self.assertEqual(result["status"], "ok", result)
        self.assertEqual(Path(result["release_dir"]), out.resolve() / "release" / "Demo-1.2.3")
        self.assertTrue(Path(result["zip_path"]).is_file())
        self.assertIn("README.md", result["files"])
        self.assertEqual(result["missing_extra_files"], [str(self.project / "missing.txt")])
        self.assertFalse((self.project / "release").exists())

    def test_build_root_from_config(self):
        root = s.TMP / "builds" / "root"
        s.set_config(self, "local.yaml", f"local:\n  build_root: {root.as_posix()}\n")
        self.fake_build(root / "Demo")
        result = self.pack()
        self.assertEqual(Path(result["release_dir"]).parent.parent, (root / "Demo").resolve())

    def test_defaults_to_project_without_build_root(self):
        s.set_config(self, "local.yaml", "local:\n  max_exec_timeout: 30\n")
        self.fake_build(self.project)
        self.assertEqual(Path(self.pack()["release_dir"]).parent.parent, self.project.resolve())

    def test_rejects_unsafe_names(self):
        self.assertEqual(self.ap.run({"entry": str(self.project / "main.py"), "name": "../x"})["error_code"],
                         tc.ERR_INVALID_INPUT)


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
