"""Structural tests for the Prefect flow `perpl-installer` (NEW tests).

These verify the flow is registered by name and dispatches only the
"prefect"-phase steps, by inspecting the source with `ast` — no `prefect`
import is required at test time.
"""
from __future__ import annotations

import ast
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

FLOW_PATH = Path(__file__).resolve().parent / "flow.py"


class TestFlowStructure(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tree = ast.parse(FLOW_PATH.read_text(encoding="utf-8"))

    def test_registered_by_name(self):
        names = []
        for node in ast.walk(self.tree):
            if isinstance(node, ast.FunctionDef):
                for dec in node.decorator_list:
                    if (isinstance(dec, ast.Call) and
                            isinstance(dec.func, ast.Name) and dec.func.id == "flow"):
                        for kw in dec.keywords:
                            if kw.arg == "name" and isinstance(kw.value, ast.Constant):
                                names.append(kw.value.value)
        self.assertIn("perpl-installer", names)

    def test_dispatches_prefect_phase_only(self):
        src = FLOW_PATH.read_text(encoding="utf-8")
        self.assertIn('s.phase == "prefect"', src)
        self.assertIn("run_steps", src)

    def test_imports_portable_installer(self):
        src = FLOW_PATH.read_text(encoding="utf-8")
        self.assertIn("from installer", src)


if __name__ == "__main__":
    unittest.main()
