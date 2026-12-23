"""Benchmark corpus (benchmark/): the synthetic v1 corpus must match
its hand-authored expectations end to end.

This runs the same runner a user runs
(``python3 benchmark/run_benchmark.py``) as a subprocess and asserts
its exit code. The corpus is the published proof for the shipped
behaviours — if the tool's behaviour drifts from the documented
expectations, this test goes red instead of the proof page quietly
going stale.
"""

import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).parent.parent


class BenchmarkCorpusTest(unittest.TestCase):
    def test_corpus_matches_expectations(self):
        proc = subprocess.run(
            [sys.executable, str(ROOT / "benchmark" / "run_benchmark.py")],
            cwd=ROOT, capture_output=True, text=True, timeout=600)
        self.assertEqual(proc.returncode, 0,
                         proc.stdout + proc.stderr)
        self.assertIn("cases match their expectations", proc.stdout)


if __name__ == "__main__":
    unittest.main()
