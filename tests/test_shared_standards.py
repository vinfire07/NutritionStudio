"""Shared policy synchronization using only temporary project checkouts."""
from contextlib import redirect_stdout
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools import sync_project_standards as sync


class SharedStandardsTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.source = self.root / "NutritionStudio"
        self.source.mkdir()
        for name in sync.SHARED_FILES[:2]:
            (self.source / name).write_text(sync.MARKER + "\nReviewed shared policy\n")
        (self.source / "tools").mkdir()
        (self.source / sync.SHARED_FILES[2]).write_bytes(Path(sync.__file__).read_bytes())

    def run_sync(self, check=False):
        output = io.StringIO()
        args = ["--source-project", str(self.source), "--projects-root", str(self.root)]
        with redirect_stdout(output):
            status = sync.main(args + (["--check"] if check else []))
        return status, output.getvalue()

    def contents(self):
        return {str(path.relative_to(self.root)): path.read_bytes()
                for path in self.root.rglob("*") if path.is_file()}

    def test_check_reports_drift_without_writing(self):
        target = self.root / "Billwise"
        target.mkdir()
        (target / "AGENTS.md").write_text("Existing project-specific rules")
        before = self.contents()
        status, output = self.run_sync(check=True)
        self.assertEqual(status, 1)
        self.assertIn("DIFF", output)
        self.assertIn("MISSING", output)
        self.assertEqual(self.contents(), before)
        self.assertFalse((target / "tools").exists())

    def test_synchronizes_projects_and_optional_parent_preserving_local_rules(self):
        for name in sync.PROJECT_NAMES:
            project = self.root / name
            project.mkdir(exist_ok=True)
            (project / "PROJECT_INSTRUCTIONS.md").write_text("Local rules: " + name)
        for name in sync.SHARED_FILES[:2]:
            (self.root / name).write_text(sync.MARKER + "\nOlder workspace copy\n")
        self.assertEqual(self.run_sync()[0], 0)
        for name in sync.PROJECT_NAMES:
            project = self.root / name
            for filename in sync.SHARED_FILES:
                self.assertEqual((project / filename).read_bytes(), (self.source / filename).read_bytes())
            self.assertEqual((project / "PROJECT_INSTRUCTIONS.md").read_text(), "Local rules: " + name)
        for name in sync.SHARED_FILES[:2]:
            self.assertEqual((self.root / name).read_bytes(), (self.source / name).read_bytes())
        self.assertFalse((self.root / "tools").exists())
        self.assertEqual(self.run_sync(check=True)[0], 0)
        self.assertIn("Synchronized 0 file(s)", self.run_sync()[1])

    def test_standalone_checkout_leaves_unrelated_parent_files_alone(self):
        (self.root / "AGENTS.md").write_text("Unrelated parent instructions")
        self.assertEqual(self.run_sync()[0], 0)
        self.assertEqual((self.root / "AGENTS.md").read_text(), "Unrelated parent instructions")
        self.assertFalse((self.root / "PROJECT_STANDARDS.md").exists())
        self.assertFalse((self.root / "Billwise").exists())
        self.assertFalse((self.root / "ArboleafGenerator").exists())
        status, output = self.run_sync(check=True)
        self.assertEqual(status, 0)
        self.assertIn("Unavailable sibling checkouts", output)

    def test_discovers_future_project_with_managed_standards(self):
        future = self.root / "FutureApp"
        future.mkdir()
        (future / "PROJECT_STANDARDS.md").write_text(sync.MARKER + "\nOld policy")
        self.assertEqual(self.run_sync()[0], 0)
        self.assertEqual((future / "AGENTS.md").read_bytes(), (self.source / "AGENTS.md").read_bytes())

    def test_failed_publication_preserves_prior_file_and_cleans_temporary(self):
        target = self.root / "policy.md"
        target.write_bytes(b"previous")
        with patch.object(sync.os, "replace", side_effect=PermissionError("blocked")):
            with self.assertRaises(PermissionError):
                sync.publish(target, b"previous", b"new")
        self.assertEqual(target.read_bytes(), b"previous")
        self.assertFalse(list(self.root.glob(".project_standards_*.tmp")))

    def test_concurrent_change_is_preserved_instead_of_overwritten(self):
        target = self.root / "policy.md"
        target.write_bytes(b"other edit")
        with self.assertRaisesRegex(ValueError, "changed during synchronization"):
            sync.publish(target, b"previous", b"new")
        self.assertEqual(target.read_bytes(), b"other edit")
        self.assertFalse(list(self.root.glob(".project_standards_*.tmp")))

    def test_unmanaged_source_is_rejected(self):
        (self.source / "AGENTS.md").write_text("Not shared instructions")
        with self.assertRaisesRegex(ValueError, "Not a managed shared policy"):
            sync.synchronization_plan(self.source, self.root)
