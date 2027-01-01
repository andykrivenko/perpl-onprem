"""Шаг 12: чистится тот список конфликтов, куда записан файл (D63, Б8).

Дерево config копируется с -Conflicts ([ref]$cfgConflicts). Отличающийся
config\\opencode.jsonc по решению шага не блокер: движок читает свой файл в
C:\\ProgramData\\opencode. Но чистка шла по общему списку $conflicts, где этого
файла никогда не было, поэтому запись оставалась в $cfgConflicts и шаг 12
краснел на файле, который сам же объявлен не блокером.

Второе требование Б8 — отказ по остальным отличающимся файлам config обязан
называть файл и причину и действительно останавливать шаг, а не описывать это
словами. Проверяется и текст отказа, и порядок: откат скопированного
зарегистрирован раньше отказа, смешанного состояния не остаётся.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "installer" / "fok" / "modules" / "12-catalog.ps1"


def _text() -> str:
    return MODULE.read_bytes().decode("utf-8-sig")


def _bs(count: int = 1) -> str:
    """Обратная косая черта: в тексте модуля она одна, в литерале теста их не счесть."""
    return chr(92) * count


FILTER = (
    "$cfgConflicts = @($cfgConflicts | Where-Object { $_ -notmatch '(^|"
    + _bs(2)
    + ")opencode"
    + _bs()
    + ".jsonc$' })"
)


class ConflictListTests(unittest.TestCase):
    """Чистка идёт по тому списку, который несёт конфликт."""

    def test_config_conflicts_are_cleaned_where_they_are_recorded(self) -> None:
        self.assertIn(FILTER, _text(), "отличающийся config" + _bs() + "opencode.jsonc остаётся в конфликтах config")

    def test_config_tree_records_into_that_list(self) -> None:
        self.assertIn(
            "Copy-PerplTree -Src $cfgSrc -Dst (Join-Path $script:Root 'config') -CopiedList ([ref]$copied) -Conflicts ([ref]$cfgConflicts)",
            _text(),
        )

    def test_live_filters_remove_the_engine_config_and_keep_the_others(self) -> None:
        pwsh = shutil.which("pwsh") or ("/tmp/pwsh/pwsh" if Path("/tmp/pwsh/pwsh").exists() else None)
        if pwsh is None:
            self.skipTest("pwsh недоступен: чистка списков не проверяется живьём")
        text = _text()
        lines = [
            line.strip()
            for line in text.splitlines()
            if re.match(r"^\s*\$\w+ = @\(\$\w+ \| Where-Object \{ \$_ -notmatch .*opencode", line)
        ]
        self.assertTrue(lines, "в модуле нет ни одной чистки списка конфликтов")
        script = "$ErrorActionPreference = 'Stop'\n"
        script += "$conflicts = @('opencode.jsonc', 'other.txt')\n"
        script += "$cfgConflicts = @('opencode.jsonc', 'ngrok-policy.yml')\n"
        script += "\n".join(lines) + "\n"
        script += "Write-Output ('conflicts=' + ($conflicts -join ','))\n"
        script += "Write-Output ('cfgConflicts=' + ($cfgConflicts -join ','))\n"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "probe.ps1"
            path.write_text(script, encoding="utf-8")
            proc = subprocess.run(
                [pwsh, "-NoProfile", "-File", str(path)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
                check=False,
            )
        self.assertEqual(proc.returncode, 0, proc.stderr[:400])
        self.assertIn("cfgConflicts=ngrok-policy.yml", proc.stdout)
        self.assertIn("conflicts=other.txt", proc.stdout)


class ConfigRefusalSubstanceTests(unittest.TestCase):
    """Отказ по config называет файл, причину и правда останавливает шаг."""

    def test_refusal_names_the_files_with_their_directory(self) -> None:
        expected = "$cfgList = (@($cfgConflicts | ForEach-Object { 'config" + _bs() + "' + $_ }) -join ', ')"
        self.assertIn(expected, _text())

    def test_refusal_is_a_real_stop_statement(self) -> None:
        text = _text()
        start = text.index("if ($cfgConflicts.Count -gt 0) {")
        block = text[start : text.index("if ($conflicts.Count -gt 0) {")]
        self.assertIn("throw (", block, "отказ по config обязан останавливать шаг")
        self.assertIn("каталог config на узле отличается от пакета", block)
        self.assertIn("переживает снятие установки намеренно", block)
        self.assertIn("Замена силой затёрла бы значение токена", block)

    def test_rollback_is_registered_before_the_refusal(self) -> None:
        text = _text()
        self.assertLess(
            text.index("Register-PerplRollback -Undo {"),
            text.index("if ($cfgConflicts.Count -gt 0) {"),
            "отказ раньше регистрации откатa оставит смешанное состояние",
        )

    def test_engine_config_is_named_as_a_decision_of_step_09(self) -> None:
        text = _text()
        self.assertIn(
            "Write-Host 'config" + _bs() + "opencode.jsonc существует и отличается от шаблона пакета",
            text,
        )
        self.assertIn("(шаг 09-engine)", text)


if __name__ == "__main__":
    unittest.main()
