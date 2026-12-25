import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).parents[1] / "tools" / "aicr.py"
SPEC = importlib.util.spec_from_file_location("aicr", SCRIPT)
aicr = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(aicr)


def finding(severity="Medium", reviewer_id="R-1"):
    return {
        "id": reviewer_id, "rule_id": "COR-002", "severity": severity,
        "confidence": "high", "file": "src/a.py", "line": 7,
        "evidence": "observable evidence", "title": "edge case",
        "impact": "request fails", "recommendation": "handle empty input"
    }


class AicrTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.policy = aicr.load_policy()
        cls.schema = aicr.load_schema()

    def test_deduplicates_same_location_and_rule(self):
        result = aicr.deduplicate([finding("Medium", "A"), finding("High", "B")], self.policy["levels"])
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["severity"], "High")

    def test_critical_blocks_even_with_positive_score(self):
        text, blocked = aicr.render([("agent.json", {"commit_sha": "abc"})], [finding("Critical")], self.policy)
        self.assertTrue(blocked)
        self.assertIn("BLOCKED", text)
        self.assertIn("60/100", text)

    def test_low_findings_do_not_block(self):
        _, blocked = aicr.render([("agent.json", {"commit_sha": "abc"})], [finding("Low")], self.policy)
        self.assertFalse(blocked)

    def test_rejects_missing_required_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.json"
            path.write_text(json.dumps({"reviewer": "x", "commit_sha": "abc", "findings": [{"id": "x"}]}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "missing required properties"):
                aicr.load_reports([path], self.policy, self.schema)

    def test_rejects_mixed_commit_reports(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = Path(tmp) / "first.json"
            second = Path(tmp) / "second.json"
            first.write_text(json.dumps({"reviewer": "one", "commit_sha": "a" * 40, "findings": []}), encoding="utf-8")
            second.write_text(json.dumps({"reviewer": "two", "commit_sha": "b" * 40, "findings": []}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "different commit_sha"):
                aicr.load_reports([first, second], self.policy, self.schema)

    def test_rejects_stale_report_and_missing_reviewer(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "review.json"
            path.write_text(json.dumps({"reviewer": "correctness-agent", "commit_sha": "a" * 40, "findings": []}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "stale report"):
                aicr.load_reports([path], self.policy, self.schema, expected_commit="b" * 40)
            with self.assertRaisesRegex(ValueError, "missing required reviewer"):
                aicr.load_reports([path], self.policy, self.schema, required_reviewers=["security-agent"])

    def test_rejects_bad_sha_and_wrong_file_role(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "review.json"
            path.write_text(json.dumps({"reviewer": "correctness-agent", "commit_sha": "short", "findings": []}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "40-character hexadecimal"):
                aicr.load_reports([path], self.policy, self.schema)
            sha = "a" * 40
            path.write_text(json.dumps({"reviewer": "security-agent", "commit_sha": sha, "findings": []}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "expected reviewer correctness-agent"):
                aicr.load_reports([path], self.policy, self.schema, reviewer_for={str(path): "correctness-agent"})

    def test_rejects_non_positive_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad-line.json"
            item = finding()
            item["line"] = 0
            path.write_text(json.dumps({"reviewer": "one", "commit_sha": "a", "findings": [item]}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "below minimum"):
                aicr.load_reports([path], self.policy, self.schema)

    def test_rejects_non_string_finding_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad-title.json"
            item = finding()
            item["title"] = 17
            path.write_text(json.dumps({"reviewer": "one", "commit_sha": "a", "findings": [item]}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "expected string"):
                aicr.load_reports([path], self.policy, self.schema)

    def test_schema_validation_rejects_non_object_and_empty_title(self):
        with self.assertRaisesRegex(ValueError, "expected object"):
            aicr.validate_schema(None, self.schema)
        item = finding()
        item["title"] = ""
        report = {"reviewer": "one", "commit_sha": "abc", "findings": [item]}
        with self.assertRaisesRegex(ValueError, "minLength"):
            aicr.validate_schema(report, self.schema)

    def test_schema_validation_rejects_missing_report_root(self):
        with self.assertRaisesRegex(ValueError, "missing required properties: reviewer"):
            aicr.validate_schema({"commit_sha": "abc", "findings": []}, self.schema)

    def test_policy_rejects_invalid_score_configuration(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "policy.json"
            invalid = dict(self.policy)
            invalid["score"] = dict(self.policy["score"], floor=101)
            path.write_text(json.dumps(invalid), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "floor must be between"):
                aicr.load_policy(path)


if __name__ == "__main__":
    unittest.main()
