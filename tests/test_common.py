"""skills/_lib/toolshed_common.py: envelope, containment, locking, audit."""
import json
import os
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import _support as s

tc = s.tc


class Envelope(unittest.TestCase):
    def test_ok_and_err_shapes(self):
        self.assertEqual(tc.ok(a=1), {"status": "ok", "a": 1})
        self.assertEqual(tc.err(tc.ERR_TIMEOUT, "slow"),
                         {"status": "error", "error_code": "ERR_TIMEOUT", "message": "slow"})


class Containment(unittest.TestCase):
    roots = [str(s.SANDBOX)]

    def test_inside_and_root_itself(self):
        self.assertEqual(tc.contained(s.SANDBOX / "a" / "b.txt", self.roots), (s.SANDBOX / "a" / "b.txt").resolve())
        self.assertIsNotNone(tc.contained(s.SANDBOX, self.roots))

    def test_escapes_are_refused(self):
        for path in (s.SANDBOX / ".." / "outside" / "secret.txt",
                     s.OUTSIDE / "secret.txt",
                     Path(str(s.SANDBOX) + "2") / "x",      # sibling sharing the name prefix
                     Path.home()):
            with self.subTest(path=str(path)):
                self.assertIsNone(tc.contained(path, self.roots))

    def test_is_path_like(self):
        for arg, expected in (("", False), ("-la", False), ("hello", False), ("a/b", True), ("a\\b", True),
                              ("..", True), ("~", True), ("--output=x", False), ("--output=../x", True),
                              (str(s.OUTSIDE), True)):
            with self.subTest(arg=arg):
                self.assertEqual(tc.is_path_like(arg), expected)

    def test_drive_relative_path_is_path_like(self):
        # on Windows `D:secret` means <current dir of D:>\secret
        self.assertTrue(tc.is_path_like("D:secret"))
        self.assertTrue(tc.is_path_like("c:"))


class AtomicWriteAndLock(unittest.TestCase):
    def setUp(self):
        self.dir = s.TMP / f"lock-{self._testMethodName}"
        self.dir.mkdir(exist_ok=True)

    def test_atomic_write_leaves_no_temp_file(self):
        target = self.dir / "f.json"
        tc.atomic_write(target, "one")
        tc.atomic_write(target, "two")
        self.assertEqual(target.read_text(encoding="utf-8"), "two")
        self.assertEqual([p.name for p in self.dir.iterdir()], ["f.json"])

    def test_lock_is_exclusive_and_released(self):
        target = self.dir / "f"
        with tc.file_lock(target):
            with self.assertRaises(tc.LockTimeout):
                with tc.file_lock(target, timeout=0.2):
                    pass
        self.assertFalse((self.dir / "f.lock").exists())
        with tc.file_lock(target, timeout=0.2):
            pass

    def test_stale_lock_is_reclaimed(self):
        lock = self.dir / "f.lock"
        lock.write_text("99999")
        old = time.time() - 120
        os.utime(lock, (old, old))
        with tc.file_lock(self.dir / "f", timeout=1, stale_after=60):
            pass

    def test_no_lost_updates_under_contention(self):
        counter = self.dir / "counter"
        counter.write_text("0")

        def bump():
            for _ in range(25):
                with tc.file_lock(counter):
                    tc.atomic_write(counter, str(int(counter.read_text()) + 1))

        threads = [threading.Thread(target=bump) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(counter.read_text(), "100")


class Audit(unittest.TestCase):
    def setUp(self):
        s.reset_logs()

    def test_append_only_json_lines(self):
        tc.audit_log({"actor": "a", "machine": "m1"})
        tc.audit_log({"actor": "b", "machine": "m2"})
        entries = s.audit_entries()
        self.assertEqual([e["actor"] for e in entries], ["a", "b"])
        self.assertTrue(all("timestamp" in e for e in entries))

    def test_query_filters_and_skips_corrupt_lines(self):
        tc.audit_log({"actor": "a", "machine": "m1"})
        with open(s.ROOT / "logs" / "audit.log.jsonl", "a", encoding="utf-8") as f:
            f.write("{not json\n")
        tc.audit_log({"actor": "b", "machine": "m1"})
        tc.audit_log({"actor": "a", "machine": "m2"})
        self.assertEqual(len(tc.audit_query()), 3)
        self.assertEqual([e["machine"] for e in tc.audit_query(actor="a")], ["m1", "m2"])
        self.assertEqual([e["actor"] for e in tc.audit_query(machine="m1")], ["a", "b"])
        self.assertEqual(len(tc.audit_query(limit=1)), 1)

    def test_lock_timeout_spills_instead_of_dropping(self):
        def locked(*a, **k):
            raise tc.LockTimeout("busy")

        with mock.patch.object(tc, "file_lock", locked):
            tc.audit_log({"actor": "spilled"})
        spill = list((s.ROOT / "logs" / "audit-spill").glob("*.json"))
        self.assertEqual(len(spill), 1)
        self.assertEqual(json.loads(spill[0].read_text(encoding="utf-8"))["actor"], "spilled")


class Config(unittest.TestCase):
    def test_minimal_parser_reads_local_yaml_shape(self):
        text = ("# c\nlocal:\n  roots:\n    - ~/a\n    - '~/b'\n  n: 5  # note\n  flag: true\n"
                "  empty:\n  flow: [x, 'y z', 3]\n  none: []\n  url: \"http://h:1\"\nnext: 1\n")
        self.assertEqual(tc._minimal_yaml_parse(text), {
            "local": {"roots": ["~/a", "~/b"], "n": 5, "flag": True, "empty": None,
                      "flow": ["x", "y z", 3], "none": [], "url": "http://h:1"},
            "next": 1})

    def test_minimal_parser_matches_pyyaml_on_shipped_configs(self):
        import yaml
        for name in ("local.yaml", "safety.yaml", "audit_policy.yaml"):
            with self.subTest(config=name):
                text = (s.REPO / "config" / name).read_text(encoding="utf-8")
                self.assertEqual(tc._minimal_yaml_parse(text), yaml.safe_load(text))

    def test_load_config_section_without_pyyaml(self):
        s.block_module(self, "yaml")
        cfg = tc.load_config_section("local.yaml", "local")
        self.assertEqual(cfg["sandbox_roots"], [s.SANDBOX.as_posix()])
        self.assertEqual(cfg["max_exec_timeout"], 30)

    def test_get_entry_needs_pyyaml(self):
        s.block_module(self, "yaml")
        entry, error = tc.get_entry("machines.yaml", "machines", "example-host")
        self.assertIsNone(entry)
        self.assertIn("PyYAML", error)


if __name__ == "__main__":
    unittest.main()
