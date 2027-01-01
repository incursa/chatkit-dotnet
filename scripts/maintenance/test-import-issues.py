"""Exercise the issue importer offline with the Workbench JSON contract."""

import json
from pathlib import Path
import runpy
from subprocess import CompletedProcess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


import_issues = runpy.run_path(str(Path(__file__).with_name("import-issues.py")))["import_issues"]


class ImportTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.items = Path(folder.name) / "items"
        self.items.mkdir()
        (self.items / "README.md").touch()
        self.out = Path(folder.name) / "out"
        self.issue = {"repo": "owner/project", "number": 12}
        self.changes = {"dryRun": True, "warnings": [], "conflicts": [], "imported": [{"issue": self.issue}]}
        self.filename = "TASK-0009-add-tests.md"
        self.imports = 0

    def invoke(self, command, **kwargs):
        self.assertEqual(command[:6], ["dotnet", "tool", "run", "workbench", "--", "--format"])
        if command[7] == "sync":
            self.assertIn("--dry-run", command)
            data = {"dryRun": True, "items": self.changes}
        else:
            self.assertEqual(command[7:], ["item", "import", "--issue", "12"])
            self.imports += 1
            (self.items / self.filename).write_text("new work item", encoding="utf-8")
            data = {"items": [{"issue": self.issue}]}
        return CompletedProcess(command, 0, json.dumps({"ok": True, "data": data}))

    def run_import(self):
        with patch("subprocess.run", side_effect=self.invoke):
            return import_issues("owner/project", self.items, self.out)

    def test_review_contains_only_new_items(self):
        self.changes["imported"] *= 2
        self.assertTrue(self.run_import())
        self.assertEqual(1, self.imports)
        self.assertEqual([self.filename], [path.name for path in self.out.iterdir()])

    def test_empty_plan_skips_pull_request(self):
        self.changes["imported"] = []
        self.assertFalse(self.run_import())
        self.assertFalse(self.out.exists())

    def test_other_repository_is_rejected(self):
        self.issue["repo"] = "owner/other"
        with self.assertRaises(ValueError):
            self.run_import()
        self.assertEqual(0, self.imports)

    def test_incomplete_plan_is_rejected(self):
        self.changes["warnings"] = ["Issue fetch failed"]
        with self.assertRaises(ValueError):
            self.run_import()
        self.assertEqual(0, self.imports)

    def test_unexpected_output_is_rejected(self):
        self.filename = "scratch.config"
        with self.assertRaises(ValueError):
            self.run_import()


if __name__ == "__main__":
    unittest.main()
