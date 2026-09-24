"""safety skills: permission_guard (default deny) and restricted_exec (allowlist, no shell, contained)."""
import os
import shutil
import unittest

import _support as s

guard = s.script("permission_guard")
restricted = s.script("restricted_exec")
DENIED = s.tc.ERR_PERMISSION_DENIED


class PermissionGuard(unittest.TestCase):
    def setUp(self):
        s.reset_logs()

    def decide(self, actor, action, target="local"):
        result = guard.run({"actor": actor, "action": action, "target": target})
        self.assertEqual(result["status"], "ok", result)
        return result["decision"]

    def test_member_allowed_listed_skill(self):
        self.assertEqual(self.decide(s.ACTOR, "system_profile"), "allow")

    def test_usernames_are_case_insensitive(self):
        self.assertEqual(self.decide(s.ACTOR.upper(), "system_profile"), "allow")
        self.assertEqual(self.decide(s.ACTOR.lower(), "system_profile"), "allow")

    def test_unknown_actor_denied(self):
        self.assertEqual(self.decide("mallory", "system_profile"), "deny")

    def test_unlisted_skill_denied(self):
        self.assertEqual(self.decide(s.ACTOR, "remote_shell", "box-a"), "deny")

    def test_allowed_targets_restrict(self):
        self.assertEqual(self.decide(s.INFRA_ACTOR, "remote_shell", "box-a"), "allow")
        self.assertEqual(self.decide(s.INFRA_ACTOR, "remote_shell", "box-b"), "deny")

    def test_empty_allowed_skills_means_nothing(self):
        s.set_config(self, "permissions.yaml", "roles:\n  - name: r\n    members: [Tester]\n")
        self.assertEqual(self.decide(s.ACTOR, "system_profile"), "deny")

    def test_missing_permissions_file_fails_closed(self):
        s.set_config(self, "permissions.yaml", None)
        self.assertEqual(self.decide(s.ACTOR, "system_profile"), "deny")

    def test_missing_pyyaml_fails_closed(self):
        s.block_module(self, "yaml")
        self.assertEqual(self.decide(s.ACTOR, "system_profile"), "deny")

    def test_every_decision_is_audited(self):
        self.decide(s.ACTOR, "system_profile")
        self.decide("mallory", "system_profile")
        self.assertEqual([e["decision"] for e in s.audit_entries()], ["allow", "deny"])

    def test_actor_and_action_required(self):
        self.assertEqual(guard.run({"actor": s.ACTOR})["error_code"], s.tc.ERR_INVALID_INPUT)


class RestrictedExec(unittest.TestCase):
    def assertRefused(self, req):
        result = restricted.run(req)
        self.assertEqual(result.get("error_code"), DENIED, result)

    def test_command_not_allowlisted(self):
        for argv in (["python", "-c", "print(1)"], ["cmd", "/c", "dir"], ["powershell", "-c", "ls"], ["rm", "x"]):
            with self.subTest(argv=argv):
                self.assertRefused({"argv": argv})

    def test_shell_operators_refused(self):
        for arg in ("a;b", "a|b", "a&&b", "$(whoami)", "`whoami`", "a>b", "a<b"):
            with self.subTest(arg=arg):
                self.assertRefused({"argv": ["echo", arg]})

    def test_git_limited_to_read_only_subcommands(self):
        for argv in (["git", "push"], ["git", "commit", "-m", "x"], ["git"]):
            with self.subTest(argv=argv):
                self.assertRefused({"argv": argv})

    def test_writer_and_runner_flags_refused(self):
        for argv in (["find", ".", "-exec", "rm", "{}"], ["find", ".", "-delete"], ["find", ".", "-fprint", "x"],
                     ["git", "diff", "--output=x"], ["git", "log", "--ext-diff"], ["git", "status", "-c"]):
            with self.subTest(argv=argv):
                self.assertRefused({"argv": argv})

    def test_path_arguments_must_stay_in_sandbox(self):
        outside = str(s.OUTSIDE / "secret.txt")
        for argv in (["cat", outside], ["cat", "../outside/secret.txt"], ["cat", "..\\outside\\secret.txt"],
                     ["grep", "--file=" + outside, "x"], ["cat", "~/secret.txt"]):
            with self.subTest(argv=argv):
                self.assertRefused({"argv": argv})

    @unittest.skipUnless(os.name == "nt", "drive-relative paths are Windows-only")
    def test_other_drive_relative_path_refused(self):
        # `cat X:secret.txt` reads <current dir of X:>\secret.txt - outside a sandbox on another drive
        other = "C" if s.SANDBOX.drive.upper() == "D:" else "D"
        for argv in (["cat", f"{other}:secret.txt"], ["grep", "x", f"{other}:..\\secret.txt"],
                     ["grep", f"--file={other}:secret.txt", "x"]):
            with self.subTest(argv=argv):
                self.assertRefused({"argv": argv})
        self.assertRefused({"command": f"cat {other}:secret.txt"})

    def test_cwd_must_be_in_sandbox(self):
        self.assertRefused({"argv": ["ls"], "cwd": str(s.OUTSIDE)})

    def test_invalid_argv(self):
        for req in ({}, {"argv": []}, {"argv": "ls"}, {"argv": ["ls", 3]}, {"command": "echo 'unclosed"}):
            with self.subTest(req=req):
                self.assertEqual(restricted.run(req)["error_code"], s.tc.ERR_INVALID_INPUT)

    @unittest.skipUnless(shutil.which("cat"), "needs cat on PATH (Git for Windows usr/bin)")
    def test_allowed_command_runs_in_sandbox(self):
        (s.SANDBOX / "hello.txt").write_text("hello sandbox", encoding="utf-8")
        result = restricted.run({"argv": ["cat", "hello.txt"]})
        self.assertEqual(result["status"], "ok", result)
        self.assertEqual(result["stdout"].strip(), "hello sandbox")
        self.assertEqual(os.path.normcase(result["cwd"]), os.path.normcase(str(s.SANDBOX.resolve())))

    @unittest.skipUnless(os.name == "nt" and shutil.which("cat"), "Windows with cat on PATH")
    def test_command_string_keeps_windows_backslashes(self):
        (s.SANDBOX / "sub dir").mkdir(exist_ok=True)
        (s.SANDBOX / "sub dir" / "f.txt").write_text("x", encoding="utf-8")
        for command in (r'cat "sub dir\f.txt"', r"cat 'sub dir\f.txt'", f'cat "{s.SANDBOX}\\sub dir\\f.txt"'):
            with self.subTest(command=command):
                result = restricted.run({"command": command})
                self.assertEqual(result.get("exit_code"), 0, result)

    @unittest.skipUnless(os.name == "nt", "backslash paths are Windows-only")
    def test_command_string_backslash_escape_still_refused(self):
        self.assertRefused({"command": r"cat ..\outside\secret.txt"})


if __name__ == "__main__":
    unittest.main()
