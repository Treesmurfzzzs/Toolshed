"""Regression tests for the fixes to the Notebook / orchestration skills (review 2026-09-27)."""
import io
import json
import os
import shutil
import tarfile
import unittest
from unittest import mock

import _support as s

tc = s.tc


class Case(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(s.ROOT / "state" / "stores", ignore_errors=True)
        patcher = mock.patch.dict(os.environ, {"TOOLSHED_ACTOR": s.ACTOR})
        patcher.start()
        self.addCleanup(patcher.stop)

    def ok(self, skill, **req):
        result = s.script(skill).run(req)
        self.assertEqual(result["status"], "ok", result)
        return result


class Envelope(unittest.TestCase):
    def test_ok_never_lets_a_skill_overwrite_the_envelope(self):
        self.assertEqual(tc.ok(status="running", x=1), {"status": "ok", "state": "running", "x": 1})
        self.assertEqual(tc.ok(status="a", state="b"), {"status": "ok", "state": "b", "status_value": "a"})


class Results(Case):
    def test_successes_read_as_successes(self):
        self.ok("agent_orchestrator", operation="spawn_agent", agent_id="r1", persona="researcher")
        agents = self.ok("agent_orchestrator", operation="list_agents")["agents"]
        self.assertEqual([a["agent_id"] for a in agents], ["r1"])
        self.assertEqual(self.ok("agent_orchestrator", operation="terminate_agent", agent_id="r1")["agent_status"],
                         "terminated")
        self.ok("workspace_manager", operation="create", name="Research", workspace_id="ws1")
        self.assertIn("workspace_status", self.ok("workspace_manager", operation="open", workspace_id="ws1"))
        run = self.ok("pipeline_executor", operation="run", pipeline_id="p1",
                      definition={"name": "P", "steps": [{"id": "a", "name": "A", "type": "transform",
                                                          "transform": "input"}]})
        self.assertIn("pipeline_status", run)
        self.assertIn("pipeline_status", self.ok("pipeline_executor", operation="status", pipeline_id="p1"))


class ModelGateway(Case):
    def test_missing_sdk_is_a_clean_not_implemented(self):
        s.block_module(self, "openai")
        result = s.script("model_gateway").run({"operation": "chat", "provider": "openai",
                                                "messages": [{"role": "user", "content": "hi"}]})
        self.assertEqual(result["error_code"], tc.ERR_NOT_IMPLEMENTED, result)
        self.assertIn("pip install", result["message"])


class SourceManager(Case):
    sm = "source_manager"

    def test_github_urls(self):
        mod = s.script(self.sm)
        for good in ("https://github.com/psf/requests", "https://github.com/psf/requests.git"):
            self.assertTrue(mod.GITHUB_REPO.match(good), good)
        for bad in ("--upload-pack=calc #github.com", "file:///C:/x/github.com/r", "https://evil.com/github.com/a/b",
                    "https://github.com/a/b/../../x", "git@github.com:a/b", "https://github.com/a"):
            with self.subTest(url=bad):
                result = mod.run({"operation": "ingest_github", "repo_url": bad})
                self.assertEqual(result["error_code"], tc.ERR_INVALID_INPUT)

    def test_branch_and_patterns_are_validated(self):
        mod = s.script(self.sm)
        for extra in ({"branch": "--upload-pack=x"}, {"branch": "a..b"}, {"file_patterns": ["../*"]},
                      {"file_patterns": ["C:/Windows/*"]}, {"file_patterns": "*.py"}):
            with self.subTest(extra=extra):
                result = mod.run({"operation": "ingest_github", "repo_url": "https://github.com/psf/requests", **extra})
                self.assertEqual(result["error_code"], tc.ERR_INVALID_INPUT)

    def test_keyword_search_without_vector_packages(self):
        (s.SANDBOX / "a.md").write_text("Toolshed checks permissions before every skill run.", encoding="utf-8")
        (s.SANDBOX / "b.md").write_text("Bananas are yellow and grow in bunches.", encoding="utf-8")
        self.ok(self.sm, operation="ingest_file", path=str(s.SANDBOX / "a.md"), source_id="a")
        self.ok(self.sm, operation="ingest_file", path=str(s.SANDBOX / "b.md"), source_id="b")
        result = self.ok(self.sm, operation="search", query="permissions skill")
        self.assertEqual(result["search_mode"], "keyword")
        self.assertEqual([r["source_id"] for r in result["results"]], ["a"])
        self.assertGreater(result["results"][0]["score"], 0)

    def test_downloads_are_capped(self):
        mod = s.script(self.sm)
        big = io.BytesIO(b"x" * (mod.MAX_FETCH_BYTES + 10))
        with self.assertRaises(ValueError):
            mod._read_capped(big)


class RemoteContextSync(Case):
    rcs = "remote_context_sync"

    def make_bundle(self, name, members):
        mod = s.script(self.rcs)
        mod._ensure_store()
        with tarfile.open(mod._bundle_path(name), "w:gz") as tar:
            for member_name, payload in members.items():
                data = payload.encode("utf-8")
                info = tarfile.TarInfo(member_name)
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
        return mod

    def test_malicious_archive_members_are_never_written(self):
        escape = s.TMP / "escaped.txt"
        mod = self.make_bundle("evil", {"../../../../escaped.txt": "pwned", "data.json": json.dumps({"knowledge": {}})})
        self.assertEqual(mod._extract_bundle("evil"), {"knowledge": {}})
        self.assertFalse(escape.exists())

    def test_unsafe_names_in_bundle_data_are_skipped(self):
        mod = s.script(self.rcs)
        skipped = mod._apply_data({"knowledge": {"../../outside": {"x": 1}, "good.ns": {"k": 1}},
                                   "tokens": {"..\\evil": {}}})
        self.assertEqual(sorted(skipped), ["knowledge:'../../outside'", "tokens:'..\\\\evil'"])
        self.assertTrue((s.ROOT / "state" / "stores" / "agent_knowledge_share" / "good.ns.json").exists())
        self.assertFalse((s.ROOT / "state" / "outside.json").exists())

    def test_uses_toolshed_ssh_options(self):
        mod = s.script(self.rcs)
        calls = []

        def fake_run(args, timeout=None, input_text=None, cwd=None):
            calls.append((args, cwd))
            return "", "", 0
        with mock.patch.object(tc, "run_cmd", fake_run):
            ok, _ = mod._ssh_put("box-a", s.SANDBOX / "bundle.tar.gz", "~/toolshed_sync/x.tar.gz")
        args, cwd = calls[0]
        self.assertTrue(ok)
        joined = " ".join(args)
        self.assertIn("StrictHostKeyChecking=accept-new", joined)
        self.assertNotIn("StrictHostKeyChecking=no", joined)
        self.assertEqual(args[args.index("-P") + 1], "2222")
        self.assertEqual(args[-2:], ["bundle.tar.gz", "ops@10.0.0.5:~/toolshed_sync/x.tar.gz"])
        self.assertEqual(cwd, str(s.SANDBOX))

    def test_unknown_or_password_machines_are_refused(self):
        mod = s.script(self.rcs)
        self.assertFalse(mod._ssh_put("nowhere", s.SANDBOX / "b", "x")[0])
        self.assertIn("key auth only", mod._ssh_exec("box-pw", "true")[2])


if __name__ == "__main__":
    unittest.main()
