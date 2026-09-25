"""toolshed.py CLI, Claude Code skill deploy, the observation hook and its installer."""
import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

import _support as s

import claude_code_deploy as deploy  # noqa: E402  (TOOLSHED_ROOT already points at the test copy)
import claude_code_hooks as hooks  # noqa: E402


class Cli(unittest.TestCase):
    def test_list(self):
        proc = s.cli("list")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(len(proc.stdout.strip().splitlines()), len(s.rt.discover_skills()))

    def test_run_inline_and_stdin(self):
        for args, stdin in ((["run", "system_profile", '{"fields":["mem"]}'], None),
                            (["run", "system_profile"], '{"fields":["mem"]}')):
            with self.subTest(args=args):
                proc = s.cli(*args, "--actor", s.ACTOR, stdin=stdin)
                self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
                self.assertEqual(list(json.loads(proc.stdout)["profile"]), ["platform", "hostname", "mem"])

    def test_denied_exits_nonzero(self):
        proc = s.cli("run", "system_profile", "{}", "--actor", "mallory")
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(json.loads(proc.stdout)["error_code"], s.tc.ERR_PERMISSION_DENIED)

    def test_bad_json(self):
        proc = s.cli("run", "system_profile", "{nope", "--actor", s.ACTOR)
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(json.loads(proc.stdout)["error_code"], s.tc.ERR_INVALID_INPUT)

    def test_check_fix_creates_sandbox(self):
        missing = s.TMP / "cli-fix" / "sandbox"
        s.set_config(self, "local.yaml", f"local:\n  sandbox_roots:\n    - {missing.as_posix()}\n")
        self.assertIn("!! Sandbox folder", s.cli("check").stdout)
        self.assertFalse(missing.exists())
        proc = s.cli("check", "--fix")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("fixed created sandbox folder", proc.stdout)
        self.assertIn("ok Sandbox folder", proc.stdout)
        self.assertTrue(missing.is_dir())


class Deploy(unittest.TestCase):
    def setUp(self):
        self.dir = deploy.claude_skills_dir()
        self.addCleanup(shutil.rmtree, self.dir, True)

    def test_deploy_then_undeploy(self):
        results = deploy.deploy()
        self.assertFalse([v for v in results.values() if v.startswith("error")], results)
        folders = sorted(p.name for p in self.dir.iterdir())
        self.assertEqual(len(folders), len(s.rt.discover_skills()) + 1)
        text = (self.dir / "toolshed-system-profile" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("run system_profile", text)
        self.assertNotIn("scripts/system_profile.py", text)  # never the raw script
        self.assertEqual(len(deploy.undeploy()), len(folders))
        self.assertEqual(list(self.dir.iterdir()), [])

    def test_front_matter_is_valid_yaml(self):
        import yaml
        deploy.deploy()
        for skill_md in self.dir.glob("*/SKILL.md"):
            with self.subTest(skill=skill_md.parent.name):
                meta = yaml.safe_load(skill_md.read_text(encoding="utf-8").split("---")[1])
                self.assertEqual(meta["name"], skill_md.parent.name)
                self.assertGreater(len(meta["description"]), 40)     # a ": " in a purpose must not break it

    def test_hand_written_skills_are_left_alone(self):
        mine = deploy.skill_dir("system_profile")
        mine.mkdir(parents=True)
        (mine / "SKILL.md").write_text("mine", encoding="utf-8")
        self.assertTrue(deploy.deploy(["system_profile"])["system_profile"].startswith("error"))
        deploy.undeploy()
        self.assertEqual((mine / "SKILL.md").read_text(encoding="utf-8"), "mine")


class HookInstaller(unittest.TestCase):
    user_hook = {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "my-own-hook"}]}]}

    def setUp(self):
        self.path = hooks.settings_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({"theme": "dark", "hooks": self.user_hook}), encoding="utf-8")
        backup = self.path.with_name(self.path.name + ".toolshed-backup")
        self.addCleanup(backup.unlink, True)
        self.addCleanup(self.path.unlink, True)

    def settings(self):
        return json.loads(self.path.read_text(encoding="utf-8"))

    def test_install_is_idempotent_and_uninstall_restores(self):
        self.assertEqual(hooks.install()["status"], "ok")
        hooks.install()
        settings = self.settings()
        self.assertEqual(settings["theme"], "dark")
        ours = [h for g in settings["hooks"]["PreToolUse"] for h in g["hooks"] if hooks.MARK in h["command"]]
        self.assertEqual(len(ours), 1)
        self.assertTrue(hooks.status()["installed"])
        hooks.uninstall()
        self.assertEqual(self.settings(), {"theme": "dark", "hooks": self.user_hook})
        self.assertFalse(hooks.status()["installed"])

    def test_invalid_settings_are_not_touched(self):
        self.path.write_text("{broken", encoding="utf-8")
        self.assertEqual(hooks.install()["status"], "error")
        self.assertEqual(self.path.read_text(encoding="utf-8"), "{broken")


class ObservationHook(unittest.TestCase):
    hook = s.ROOT / "hooks" / "toolshed_observe.py"
    observed = s.ROOT / "logs" / "observed"

    def fire(self, stdin):
        return subprocess.run([sys.executable, str(self.hook)], input=stdin, capture_output=True, text=True,
                              timeout=30, creationflags=s.rt.NO_WINDOW)

    def test_always_exits_zero(self):
        for stdin in ("", "{broken", "[1, 2]"):
            with self.subTest(stdin=stdin):
                self.assertEqual(self.fire(stdin).returncode, 0)

    def test_records_whether_a_call_went_through_toolshed(self):
        shutil.rmtree(self.observed, ignore_errors=True)
        for command in ("python toolshed.py run system_profile", "rm -rf /tmp/x"):
            self.fire(json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash",
                                  "tool_input": {"command": command}}))
        records = sorted((json.loads(p.read_text(encoding="utf-8")) for p in self.observed.glob("*.json")),
                         key=lambda r: r["ts_ns"])
        self.assertEqual([r["via_toolshed"] for r in records], [True, False])


if __name__ == "__main__":
    unittest.main()
