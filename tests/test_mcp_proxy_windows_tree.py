"""Дерево mcp-proxy для Windows обязано быть в файле требований (дефект D60).

Установка на узле идёт `pip --require-hashes` по requirements/mcp-proxy.txt под
Windows. Генератор резолвил дерево через `pip download --platform win_amd64`, а
pip не оценивает маркеры чужой платформы: зависимость с пометкой
`sys_platform == "win32"` (pywin32) из резолва выпадала. На Windows установка
падала кодом 1, и шаг 09-bridge был красным.

Утверждения: pywin32 присутствует в файле с маркером win32 и с хешами; генератор
резолвит через uv, который маркеры цели оценивает, и отказывает без uv; ворота
проверяют дерево Windows отдельной работой на windows-latest.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REQUIREMENTS = ROOT / "requirements" / "mcp-proxy.txt"
PREFECT_REQUIREMENTS = ROOT / "requirements" / "prefect.txt"
GENERATOR = ROOT / "tools" / "gen-mcp-proxy-hashes.py"
WORKFLOW = ROOT / ".github" / "workflows" / "mcp-proxy-hashes.yml"


def _block(text: str, name: str) -> str:
    """Строка пакета со всеми продолжениями-хешами."""
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if line.startswith(name + "=="):
            block = [line]
            for follow in lines[index + 1 :]:
                if not follow.startswith("    --hash="):
                    break
                block.append(follow)
            return "\n".join(block)
    return ""


def _hashes(block: str) -> list[str]:
    return re.findall(r"--hash=sha256:([0-9a-f]{64})", block)


class WindowsTreeRequirementTests(unittest.TestCase):
    """Файл требований содержит пакет, который ставит только Windows."""

    def test_pywin32_is_pinned_with_the_windows_marker(self) -> None:
        block = _block(REQUIREMENTS.read_text(encoding="utf-8"), "pywin32")
        self.assertTrue(block, "pywin32 отсутствует в файле требований")
        self.assertIn('pywin32==312;sys_platform=="win32"', block)

    def test_pywin32_hashes_match_the_ones_already_proven_in_the_prefect_tree(self) -> None:
        here = _hashes(_block(REQUIREMENTS.read_text(encoding="utf-8"), "pywin32"))
        there = _hashes(_block(PREFECT_REQUIREMENTS.read_text(encoding="utf-8"), "pywin32"))
        self.assertEqual(len(here), 7, here)
        self.assertEqual(sorted(here), sorted(there))

    def test_every_locked_package_still_carries_hashes(self) -> None:
        text = REQUIREMENTS.read_text(encoding="utf-8")
        pins = [line for line in text.splitlines() if line and not line.startswith(("#", " ")) and "==" in line]
        self.assertGreaterEqual(len(pins), 31)
        for pin in pins:
            name = pin.split("==", 1)[0]
            self.assertTrue(_hashes(_block(text, name)), "нет хешей у " + name)


class GeneratorMarkerTests(unittest.TestCase):
    """Генератор обязан оценивать маркеры целевой платформы."""

    def test_generator_resolves_with_uv_for_both_platforms(self) -> None:
        text = GENERATOR.read_text(encoding="utf-8")
        self.assertIn('"pip", "compile"', text)
        self.assertIn('"--python-platform", platform', text)
        self.assertIn('PLATFORMS = ("windows", "linux")', text)
        self.assertNotIn("--only-binary=:all:", text, "pip не оценивает маркеры чужой платформы")
        self.assertNotIn("--abi", text)

    def test_generator_refuses_without_uv_and_names_the_reason(self) -> None:
        text = GENERATOR.read_text(encoding="utf-8")
        self.assertIn("uv is not found in PATH", text)
        self.assertIn("pywin32", text)

    def test_generator_keeps_locked_versions_so_a_regeneration_does_not_move_the_tree(self) -> None:
        text = GENERATOR.read_text(encoding="utf-8")
        self.assertIn("def locked_versions()", text)
        self.assertIn('"--constraint", str(constraints)', text)

    def test_generator_writes_the_platform_marker_only_for_single_platform_packages(self) -> None:
        text = GENERATOR.read_text(encoding="utf-8")
        self.assertIn('PLATFORM_MARKERS = {"windows": \'sys_platform=="win32"\'', text)
        self.assertIn('pin = f"{pin};{markers[name]}"', text)


class WindowsGateTests(unittest.TestCase):
    """Ворота проверяют установку на Windows, а не только на Linux."""

    def test_workflow_has_a_windows_job_installing_the_same_file(self) -> None:
        text = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("runs-on: windows-latest", text)
        self.assertIn("--require-hashes --requirement requirements/mcp-proxy.txt", text)
        self.assertIn("proxy-venv\\Scripts\\mcp-proxy --version", text)
        self.assertIn("manifest.json", text)


if __name__ == "__main__":
    unittest.main()
