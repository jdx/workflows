import tomllib
import unittest
from pathlib import Path

RULES = Path(__file__).resolve().parent.parent / "upgrade-prs.toml"


class SharedUpgradeRules(unittest.TestCase):
    def setUp(self):
        self.config = tomllib.loads(RULES.read_text())
        self.rules = self.config["upgrade_prs"]

    def test_holds_only_upgrade_rules(self):
        # mise refuses a shared file with any other table, or its own `extends`.
        self.assertEqual(list(self.config), ["upgrade_prs"])
        self.assertNotIn("extends", self.rules)

    def test_breaking_updates_wait_for_review(self):
        self.assertFalse(self.rules.get("automerge_breaking", False))
        for name, group in self.rules["groups"].items():
            with self.subTest(group=name):
                self.assertFalse(group.get("automerge_breaking", False))
                automerge = group.get("automerge", self.rules.get("automerge", False))
                if automerge and group.get("bump") and "tools" not in group:
                    self.assertEqual(group.get("breaking"), "separate")


if __name__ == "__main__":
    unittest.main()
