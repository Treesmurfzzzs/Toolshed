#!/usr/bin/env python3
"""permission_guard - check actor/action/target against permissions.yaml.
Requires PyYAML to parse the roles list structure; if PyYAML is not
installed or permissions.yaml is missing, fails closed (deny) rather than
risk a wrong parse, matching the project's default-deny principle.

Semantics: allowed_skills is the primary allow-list - empty/absent means
nothing is allowed for that role (deny), not "unrestricted". allowed_targets
is a secondary, optional restriction - empty/absent means "no target
restriction configured" rather than "no targets allowed". An actor in
several roles is allowed if any one of them permits the action on the target."""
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
    actor_key = str(actor).lower()  # OS usernames are case-insensitive on Windows
    roles = [r for r in data.get("roles", []) or []
             if str(r.get("name", "")).lower() == actor_key
             or actor_key in [str(m).lower() for m in (r.get("members") or [])]]

    def permits(role):
        allowed_targets = role.get("allowed_targets") or []
        return action in (role.get("allowed_skills") or []) and \
            ((not target) or (not allowed_targets) or (target in allowed_targets))

    granting = [r.get("name") for r in roles if permits(r)]  # any one of the actor's roles may grant
    if not roles:
        decision, reason = "deny", f"no role found for actor {actor!r}"
    elif granting:
        decision, reason = "allow", f"matched role policy ({granting[0]})"
    else:
        names = ", ".join(str(r.get("name")) for r in roles)
        decision, reason = "deny", f"action/target not permitted for role(s) {names}"

    tc.audit_log({"actor": actor, "action": action, "target": target, "decision": decision, "reason": reason})
    return tc.ok(decision=decision, reason=reason)


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))
