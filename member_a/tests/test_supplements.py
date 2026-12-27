"""Run the delivered offline cases in the normal test suite and check every script."""
import importlib.util
import subprocess
import sys
import unittest
from pathlib import Path

A = Path(__file__).resolve().parents[1]
TEST_PATH = A / 'deliverables/a_submission/pentaho_supplement/test_supplements.py'
SCRIPTS = ('fetch_release_evidence.py','select_principals.py','assess_supplements.py')


class SupplementEntrypoints(unittest.TestCase):
    def test_all_three_cli_entrypoints(self):
        for name in SCRIPTS:
            with self.subTest(script=name):
                subprocess.run([sys.executable, '-B', str(A/'tools'/name), '--help'],
                               cwd=TEST_PATH.parent, check=True, stdout=subprocess.DEVNULL)


def load_tests(loader, tests, pattern):
    spec = importlib.util.spec_from_file_location('delivered_supplements', TEST_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    tests.addTests(loader.loadTestsFromModule(module))
    return tests
