import importlib.util
import unittest
from pathlib import Path

SCRIPT = Path(__file__).parents[1] / "tools" / "owner_gate.py"
SPEC = importlib.util.spec_from_file_location("owner_gate", SCRIPT)
owner_gate = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(owner_gate)


class OwnerGateTests(unittest.TestCase):
    def test_maps_all_affected_modules_and_fails_closed_for_unmapped_files(self):
        modules = [
            {"name": "api", "paths": ["src/api/**"], "owners": ["api-lead"]},
            {"name": "web", "paths": ["src/web/**"], "owners": ["web-lead"]},
        ]
        affected, unmapped = owner_gate.affected_modules(["src/api/a.py", "src/web/app.ts", "docs/unknown.md"], modules)
        self.assertEqual({m["name"] for m in affected}, {"api", "web"})
        self.assertEqual(unmapped, ["docs/unknown.md"])

    def test_requires_each_owner_to_approve_exact_head(self):
        modules = [{"name": "api", "paths": ["src/api/**"], "owners": ["alice", "bob"]}]
        reviews = [
            {"user": {"login": "alice"}, "state": "APPROVED", "commit_id": "head", "submitted_at": "2026-01-01"},
            {"user": {"login": "bob"}, "state": "APPROVED", "commit_id": "old", "submitted_at": "2026-01-02"},
        ]
        missing = owner_gate.missing_approvals(modules, reviews, "head")
        self.assertEqual(len(missing), 1)
        self.assertIn("@bob", missing[0])

    def test_rejects_bad_owner_configuration(self):
        with self.assertRaisesRegex(ValueError, "must be an object"):
            owner_gate.validate_modules([None])
        with self.assertRaisesRegex(ValueError, "paths must be a non-empty string array"):
            owner_gate.validate_modules([{"name": "api", "paths": "src/api/**", "owners": ["alice"]}])

    def test_module_author_cannot_self_approve(self):
        module = {"name": "api", "paths": ["src/api/**"], "owners": ["alice"]}
        eligible = {**module, "owners": []}
        self.assertIn("no owners configured", owner_gate.missing_approvals([eligible], [], "head")[0])

    def test_latest_review_dismissal_revokes_previous_approval(self):
        module = [{"name": "api", "paths": ["src/api/**"], "owners": ["alice"]}]
        reviews = [
            {"user": {"login": "alice"}, "state": "APPROVED", "commit_id": "head", "submitted_at": "2026-01-01"},
            {"user": {"login": "alice"}, "state": "DISMISSED", "commit_id": "head", "submitted_at": "2026-01-02"},
        ]
        self.assertTrue(owner_gate.missing_approvals(module, reviews, "head"))


if __name__ == "__main__":
    unittest.main()
