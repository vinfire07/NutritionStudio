"""Contracts for launchers, packaged imports, and relocated CLI tools."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class ProjectLayoutTests(unittest.TestCase):
    root = Path(__file__).resolve().parents[1]

    def test_existing_import_is_the_application_module(self):
        import nutrition_app
        from nutrition_studio import app
        self.assertIs(nutrition_app, app)
        self.assertIs(nutrition_app.NutritionTrackerApp, app.NutritionTrackerApp)

    def test_both_entry_points_launch_from_another_directory(self):
        script = '''
import sys, runpy
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, sys.argv[1])
from nutrition_studio import app
with patch.object(app, "NutritionTrackerApp") as window:
    runpy.run_path(str(Path(sys.argv[1]) / "nutrition_app.py"), run_name="__main__")
    runpy.run_module("nutrition_studio", run_name="__main__")
    assert window.call_count == 2
    assert window.return_value.mainloop.call_count == 2
'''
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run([sys.executable, '-B', '-c', script, str(self.root)],
                                    cwd=directory, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_tools_support_direct_and_module_execution_without_data_changes(self):
        names = ('migrate_nutrition_data', 'benchmark_nutrition_storage',
                 'benchmark_nutrition_performance')
        with tempfile.TemporaryDirectory() as directory:
            for name in names:
                for command, cwd in (
                    ([sys.executable, '-B', str(self.root / 'tools' / (name + '.py')), '--help'], directory),
                    ([sys.executable, '-B', '-m', 'tools.' + name, '--help'], self.root),
                ):
                    with self.subTest(name=name, command=command):
                        result = subprocess.run(command, cwd=cwd, capture_output=True, text=True)
                        self.assertEqual(result.returncode, 0, result.stderr)
                        self.assertIn('usage:', result.stdout)
