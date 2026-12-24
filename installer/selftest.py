"""Run the synthetic test suite in-process (no install, no network).

Used on a clean machine to prove the installer logic before any real apply:
    python -m installer.selftest
Returns 0 when all synthetic tests pass.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path


def discover() -> unittest.TestSuite:
    loader = unittest.TestLoader()
    # tests/ sits next to installer/ inside the package root
    tests_dir = Path(__file__).resolve().parents[1] / "tests"
    if tests_dir.exists():
        return loader.discover(str(tests_dir), pattern="test_*.py")
    return unittest.TestSuite()


def main() -> int:
    suite = discover()
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
