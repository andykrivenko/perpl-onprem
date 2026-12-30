# -*- coding: utf-8 -*-
"""Подключение замка служб стека к предусловиям установщика.

Находка аудита второго порядка: stack-lock.ps1 не вызывался ниоткуда, то есть
заявленная сверка с донором не работала. Проверки держат три вещи: вызов чтения
замка стоит в предусловиях до первого шага, отсутствие файла не валит установку
(справка о доноре не обязательна), а битый файл валит до первого шага.
"""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INSTALL = ROOT / "installer" / "fok" / "install-fok.ps1"
BUILDER = ROOT / "tools" / "build-fok-package.ps1"
LOCK_HELPER = ROOT / "installer" / "fok" / "stack-lock.ps1"
MODULE_91 = ROOT / "installer" / "fok" / "modules" / "91-acceptance-82.ps1"


def text(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig")


class TestInstallerLoadsTheLock(unittest.TestCase):
    def test_helper_is_dot_sourced_before_steps(self):
        t = text(INSTALL)
        load = t.index(". $stackLockHelper")
        steps = t.index("$modules = @(")
        self.assertLess(load, steps, "замок читается до списка шагов")

    def test_missing_helper_is_a_note_and_not_a_stop(self):
        # Пакет без помощника не валит установку: справка о доноре не обязательна,
        # а молчаливого пропуска нет — пишется stack_lock = helper_absent.
        t = text(INSTALL)
        self.assertIn("$stackLockHelper = Join-Path $installerDir 'stack-lock.ps1'", t)
        self.assertIn("if ($stackLockHelperPresent) { . $stackLockHelper }", t)
        self.assertIn("if (-not $stackLockHelperPresent) {", t)
        self.assertIn("stack_lock = 'helper_absent'", t)
        block = t.split("if (-not $stackLockHelperPresent) {", 1)[1].split("}", 1)[0]
        self.assertNotIn("Fail-BeforeStart", block)

    def test_both_package_and_repo_layouts_are_searched(self):
        t = text(INSTALL)
        self.assertIn(r"(Join-Path $installerDir 'stack-services-lock.json')", t)
        self.assertIn(r"(Join-Path $installerDir 'installer\fok\stack-services-lock.json')", t)

    def test_present_lock_is_validated_and_journaled(self):
        t = text(INSTALL)
        self.assertIn("$stackLock = Read-PerplStackLock -Path $stackLockPath -RequireFields @{}", t)
        block = t.split("} elseif ($stackLockPath) {", 1)[1]
        self.assertIn("stack_lock = 'present'", block)
        self.assertIn("services = @($stackLock.doc.services).Count", block)
        self.assertIn("ts = [string]$stackLock.doc.ts", block)

    def test_absent_lock_is_a_note_not_a_stop(self):
        t = text(INSTALL)
        line = [l for l in t.splitlines() if "stack_lock = 'absent'" in l]
        self.assertEqual(len(line), 1, "отсутствие замка пишется одной записью info")
        self.assertNotIn("Fail-BeforeStart", line[0], "отсутствие справки не валит установку")

    def test_broken_lock_stops_before_first_step(self):
        t = text(INSTALL)
        block = t.split("} elseif ($stackLockPath) {", 1)[1].split("} else {", 1)[0]
        self.assertLess(block.index("Read-PerplStackLock"), block.index("Fail-BeforeStart"))
        self.assertIn("Read-PerplStackLock", block.split("Fail-BeforeStart")[0])

    def test_helper_itself_refuses_to_guess_values(self):
        t = text(LOCK_HELPER)
        self.assertIn("function Read-PerplStackLock", t)
        self.assertIn("function Test-PerplLockValue", t)
        self.assertIn("values are not guessed", t)
        self.assertIn("stack lock is not valid JSON", t)


class TestPackageCarriesTheLock(unittest.TestCase):
    def test_builder_ships_the_lock_to_the_package_root(self):
        t = text(BUILDER)
        self.assertIn(
            r"@{ src = 'installer\fok\stack-services-lock.json'; dst = 'stack-services-lock.json' }",
            t,
        )

    def test_shipped_lock_has_a_source_in_the_repository(self):
        source = ROOT / "installer" / "fok" / "stack-services-lock.json"
        self.assertTrue(source.is_file())
        self.assertGreater(source.stat().st_size, 0)


class TestAcceptanceFindsTheShippedLock(unittest.TestCase):
    def test_module_91_checks_the_package_root_first(self):
        t = text(MODULE_91)
        legacy = t.index(r"$lockPath = Join-Path $env:PERPL_INSTALLER_DIR 'installer\fok\stack-services-lock.json'")
        root = t.index(r"$lockRoot = Join-Path $env:PERPL_INSTALLER_DIR 'stack-services-lock.json'")
        self.assertLess(legacy, root, "старый путь остаётся первым источником для рабочего дерева")
        self.assertIn("if (Test-Path -LiteralPath $lockRoot) { $lockPath = $lockRoot }", t)

    def test_donor_lock_stays_a_reference_and_not_a_target(self):
        t = text(MODULE_91)
        block = t.split("$lockRoot = Join-Path", 1)[1]
        self.assertIn("donor_lock_compared", block)
        self.assertIn("donor_lock_absent", block)
        self.assertNotIn("$f2 += 'donor_lock", block, "расхождение с донором остаётся пометкой")


if __name__ == "__main__":
    unittest.main()
