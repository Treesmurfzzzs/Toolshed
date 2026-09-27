"""Test for health_check skill."""
import unittest
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import _support as s


class TestHealthCheck(unittest.TestCase):
    def setUp(self):
        self.health_check = s.script("health_check")
        self.req = lambda op, **kwargs: {"operation": op, **kwargs}

    def test_empty_request_is_error(self):
        result = self.health_check.run({})
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["error_code"], "ERR_INVALID_INPUT")

    def test_unknown_operation_is_error(self):
        result = self.health_check.run(self.req("unknown"))
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["error_code"], "ERR_INVALID_INPUT")

    def test_check_operation(self):
        result = self.health_check.run(self.req("check"))
        self.assertEqual(result["status"], "ok")
        self.assertIn("checks", result)
        self.assertIn("summary", result)
        self.assertIn("health_status", result)
        self.assertIn(result["health_status"], ("healthy", "degraded", "unhealthy"))

    def test_doctor_operation(self):
        result = self.health_check.run(self.req("doctor"))
        self.assertEqual(result["status"], "ok")
        self.assertIn("checks", result)
        self.assertIn("fixable", result)

    def test_validate_config_operation(self):
        result = self.health_check.run(self.req("validate_config"))
        self.assertEqual(result["status"], "ok")
        self.assertIn("checks", result)

    def test_invalid_operations(self):
        for op in ["list", "create", "get", "delete"]:
            result = self.health_check.run(self.req(op))
            self.assertEqual(result["status"], "error")
            self.assertEqual(result["error_code"], "ERR_INVALID_INPUT")


if __name__ == "__main__":
    unittest.main()