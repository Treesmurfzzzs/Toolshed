#!/usr/bin/env python3
"""permission_guard - check actor/action/target against permissions.yaml.
Requires PyYAML to parse the roles list structure; if PyYAML is not
installed or permissions.yaml is missing, fails closed (deny) rather than
risk a wrong parse, matching the project's default-deny principle.

Semantics: allowed_skills is the primary allow-list - empty/absent means
nothing is allowed for that role (deny), not "unrestricted". allowed_targets
is a secondary, optional restriction - empty/absent means "no target
restriction configured" rather than "no targets allowed"."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_lib"))
import toolshed_common as tc


def run(req):
    actor, action, target = req.get("actor"), req.get("action"), req.get("target")
    if not actor or not action:
        return tc.err(tc.ERR_INVALID_INPUT, "actor and action are required")

    try:
        import yaml  # type: ignore
    except ImportError:
        tc.audit_log({"actor": actor, "action": action, "target": target,
                       "decision": "deny", "reason": "PyYAML not installed; failing closed"})
        return tc.ok(decision="deny", reason="PyYAML not installed; cannot parse permissions.yaml, failing closed")

    perm_path = tc.toolshed_root() / "config" / "permissions.yaml"
    if not perm_path.exists():
        tc.audit_log({"actor": actor, "action": action, "target": target,
                       "decision": "deny", "reason": "permissions.yaml not found"})
        return tc.ok(decision="deny", reason="permissions.yaml not found; failing closed")

    data = yaml.safe_load(perm_path.read_text(encoding="utf-8")) or {}
    role = None
    actor_key = str(actor).lower()  # OS usernames are case-insensitive on Windows
    for r in data.get("roles", []) or []:
        members = [str(m).lower() for m in (r.get("members") or [])]
        if str(r.get("name", "")).lower() == actor_key or actor_key in members:
            role = r
            break

    if role is None:
        decision, reason = "deny", f"no role found for actor {actor!r}"
    else:
        allowed_skills = role.get("allowed_skills") or []
        allowed_targets = role.get("allowed_targets") or []
        skill_ok = action in allowed_skills
        target_ok = (not target) or (not allowed_targets) or (target in allowed_targets)
        decision = "allow" if skill_ok and target_ok else "deny"
        reason = "matched role policy" if decision == "allow" else f"action/target not permitted for role {role.get('name')}"

    tc.audit_log({"actor": actor, "action": action, "target": target, "decision": decision, "reason": reason})
    return tc.ok(decision=decision, reason=reason)


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))
