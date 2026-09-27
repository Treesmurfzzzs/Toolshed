#!/usr/bin/env python3
"""Toolshed Skill Generator - scaffold new skills from templates.

Usage:
    python toolshed_skill_gen.py my_skill --category local --agent local_agent
    python toolshed_skill_gen.py remote_thing --category remote --agent remote_agent
"""
import argparse
import os
import re
import sys
from pathlib import Path
from string import Template

ROOT = Path(__file__).resolve().parent
SKILLS_DIR = ROOT / "skills"
TEMPLATES_DIR = ROOT / "toolshed_templates"

SPEC_TEMPLATE = Template("""---
name: ${name}
category: ${category}
agent: ${agent}
protocol_version: 1.0
---

## Purpose
${purpose}

## Input Contract
- operation (enum: ${operations}, required)
${input_fields}

## Output Contract
${output_fields}

## Validation Rules
- operation must be one of: ${operations}
${validation_rules}

## Retry Logic
- Transient errors: up to 3 attempts for read-only operations
- Write operations: fail immediately with reason

## Side Effects
- Event emitted: `skill.action_performed`
- Audit entry: logged with timestamp, actor, outcome.

## Error Codes
- ERR_INVALID_INPUT: Input validation failed.
- ERR_PERMISSION_DENIED: ACL check failed.
- ERR_TIMEOUT: Operation exceeded timeout.
- ERR_NOT_IMPLEMENTED: Backend not available.

## Notes
- Integrates with: ${integrations}
- Config keys: none
- Implementation: scripts/${name}.py
""")

SCRIPT_TEMPLATE = Template("""#!/usr/bin/env python3
\"\"\"${name} - ${purpose}

Storage: <toolshed_root>/state/stores/${name}/
\"\"\"
import json
import os
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_lib"))
import toolshed_common as tc

# Constants
MAX_ITEMS = 1000

STORE_DIR = tc.toolshed_root() / "state" / "stores" / "${name}"


def _ensure_store():
    STORE_DIR.mkdir(parents=True, exist_ok=True)


def run(req):
    _ensure_store()
    op = req.get("operation")
    if op not in (${operations_list}):
        return tc.err(tc.ERR_INVALID_INPUT, f"unknown operation {op!r}")

    actor = os.environ.get("TOOLSHED_ACTOR", "unattributed")

    if op == "list":
        # Read-only - safe to retry
        return tc.ok(items=[])

    # Write operations below
    if op == "create":
        # TODO: implement
        return tc.err(tc.ERR_NOT_IMPLEMENTED, "create not implemented")

    if op == "get":
        # TODO: implement
        return tc.err(tc.ERR_NOT_IMPLEMENTED, "get not implemented")

    if op == "delete":
        # TODO: implement
        return tc.err(tc.ERR_NOT_IMPLEMENTED, "delete not implemented")

    return tc.err(tc.ERR_NOT_IMPLEMENTED, f"operation {op} not implemented")


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))
""")

TEST_TEMPLATE = Template("""\"\"\"Test for ${name} skill.\"\"\"
import unittest
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "skills" / "${category}" / "scripts"))
import ${name} as skill_module


class Test${class_name}(unittest.TestCase):
    def setUp(self):
        self.req = lambda op, **kwargs: {"operation": op, **kwargs}

    def test_empty_request_is_error(self):
        result = skill_module.run({})
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["error_code"], "ERR_INVALID_INPUT")

    def test_unknown_operation_is_error(self):
        result = skill_module.run(self.req("unknown"))
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["error_code"], "ERR_INVALID_INPUT")

    def test_list_operation(self):
        result = skill_module.run(self.req("list"))
        # List should succeed (read-only)
        self.assertEqual(result["status"], "ok")
        self.assertIn("items", result)

    # Add more tests for each operation


if __name__ == "__main__":
    unittest.main()
""")

CATEGORY_DEFAULTS = {
    "local": {"agent": "local_agent", "operations": "list|create|get|delete", "integrations": "shared_store, audit_logger"},
    "remote": {"agent": "remote_agent", "operations": "list|create|get|delete", "integrations": "remote_filesystem, audit_logger"},
    "hypervisor": {"agent": "hypervisor_agent", "operations": "list|create|get|delete", "integrations": "hypervisor_manager, audit_logger"},
    "cluster": {"agent": "cluster_agent", "operations": "list|create|get|delete", "integrations": "cluster_node_discovery, audit_logger"},
    "safety": {"agent": "safety_agent", "operations": "list|create|get|delete", "integrations": "permission_guard, audit_logger"},
}


def to_class_name(name):
    return "".join(p.capitalize() for p in name.split("_"))


def generate_skill(name, category, agent=None, purpose=None, force=False):
    if category not in CATEGORY_DEFAULTS:
        raise ValueError(f"Unknown category: {category}")

    defaults = CATEGORY_DEFAULTS[category]
    agent = agent or defaults["agent"]
    operations = defaults["operations"]
    integrations = defaults["integrations"]
    purpose = purpose or f"Manage {name.replace('_', ' ')} resources"

    ops_list = [f'"{o}"' for o in operations.split("|")]

    # Create spec
    spec_content = SPEC_TEMPLATE.substitute(
        name=name,
        category=category,
        agent=agent,
        purpose=purpose,
        operations=operations,
        operations_list=", ".join(ops_list),
        input_fields="# - param1 (type, required) - description\n# - param2 (type, optional) - description",
        output_fields="# - field1 (type) - description\n# - field2 (type) - description",
        validation_rules="# - param1: must match pattern\n# - param2: max 100 chars",
        integrations=integrations,
    )

    # Create script
    script_content = SCRIPT_TEMPLATE.substitute(
        name=name,
        purpose=purpose,
        operations_list=", ".join(ops_list),
    )

    # Create test
    test_content = TEST_TEMPLATE.substitute(
        name=name,
        category=category,
        class_name=to_class_name(name),
    )

    # Write files
    spec_dir = SKILLS_DIR / category
    script_dir = spec_dir / "scripts"
    test_dir = ROOT / "tests"

    spec_file = spec_dir / f"{name}.md"
    script_file = script_dir / f"{name}.py"
    test_file = test_dir / f"test_{name}.py"

    for f in [spec_file, script_file, test_file]:
        if f.exists() and not force:
            raise FileExistsError(f"{f} exists. Use --force to overwrite.")

    spec_dir.mkdir(parents=True, exist_ok=True)
    script_dir.mkdir(parents=True, exist_ok=True)
    test_dir.mkdir(parents=True, exist_ok=True)

    spec_file.write_text(spec_content, encoding="utf-8")
    script_file.write_text(script_content, encoding="utf-8")
    test_file.write_text(test_content, encoding="utf-8")

    # Make script executable
    script_file.chmod(0o755)

    return {
        "spec": str(spec_file),
        "script": str(script_file),
        "test": str(test_file),
    }


def main():
    parser = argparse.ArgumentParser(description="Generate Toolshed skill scaffold")
    parser.add_argument("name", help="Skill name (snake_case)")
    parser.add_argument("--category", choices=list(CATEGORY_DEFAULTS), default="local")
    parser.add_argument("--agent", help="Override default agent for category")
    parser.add_argument("--purpose", help="One-line purpose description")
    parser.add_argument("--force", action="store_true", help="Overwrite existing files")
    args = parser.parse_args()

    if not re.match(r"^[a-z][a-z0-9_]*$", args.name):
        sys.exit("Error: name must be snake_case (lowercase, underscores)")

    try:
        files = generate_skill(args.name, args.category, args.agent, args.purpose, args.force)
        print(f"Created skill '{args.name}' in category '{args.category}':")
        for k, v in files.items():
            print(f"  {k}: {v}")
        print(f"\nNext steps:")
        print(f"  1. Edit {files['spec']} - complete the contracts")
        print(f"  2. Implement {files['script']} - add your logic")
        print(f"  3. Add tests to {files['test']}")
        print(f"  4. Run: python toolshed.py check")
        print(f"  5. Run: python -m pytest tests/test_{args.name}.py -v")
    except FileExistsError as e:
        sys.exit(f"Error: {e}")
    except Exception as e:
        sys.exit(f"Error: {e}")


if __name__ == "__main__":
    main()