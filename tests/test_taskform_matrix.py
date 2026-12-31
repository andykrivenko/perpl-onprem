"""Пины формы задания для дифференциальной матрицы.

Контракт: контрольный вариант повторяет форму задания, доказанную живьём на laptop_2
(L1: перенаправление на командной строке, без файла-обёртки, без рабочего каталога
действия, без уровня запуска, с набором параметров L1), а каждый следующий вариант
отличается от неё ровно одним фактором формы. Матрица останавливается на первом
зависании: виновник найден, остальные варианты не гоняются. Пароль целевой учётки
уходит только в регистрацию задания, работа идёт вне дерева продукта, уборка полная.
"""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "perpl-w82-taskform-matrix.ps1"

FORM_RE = re.compile(
    r"@\{ label = '(V\d)'; note = '([^']*)'; useRunner = \$(true|false); "
    r"wd = ('[^']*'|\$env:\w+); highest = \$(true|false); l1 = \$(true|false) \}"
)


def script_text() -> str:
    return SCRIPT.read_text(encoding="utf-8")


def form_rows() -> dict:
    text = script_text()
    block = text.split("$forms = @(", 1)[1].split("\n)", 1)[0]
    rows = {}
    for match in FORM_RE.finditer(block):
        rows[match.group(1)] = {
            "note": match.group(2),
            "useRunner": match.group(3),
            "wd": match.group(4),
            "highest": match.group(5),
            "l1": match.group(6),
        }
    return rows


class TestTaskFormMatrix(unittest.TestCase):
    """Дифференциальная матрица: один фактор за раз, стоп на первом зависании."""

    def test_script_is_pure_ascii_without_bom(self):
        raw = SCRIPT.read_bytes()
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), "чистый ASCII не несёт BOM")
        raw.decode("ascii")
        self.assertNotIn(b"\r", raw)

    def test_work_root_lies_outside_the_product_tree(self):
        text = script_text()
        self.assertIn("Join-Path $env:ProgramData 'perpl-taskform-matrix'", text)
        self.assertNotIn("C:\\Perpl_onprem", text, "работа матрицы не идёт в дереве продукта")

    def test_five_variants_differ_from_the_control_by_one_factor(self):
        rows = form_rows()
        self.assertEqual(sorted(rows), ["V1", "V2", "V3", "V4", "V5"], rows)
        base = rows["V1"]
        factors = ("useRunner", "wd", "highest", "l1")
        for label in ("V2", "V3", "V4", "V5"):
            changed = [f for f in factors if rows[label][f] != base[f]]
            self.assertEqual(len(changed), 1, (label, changed, rows[label]))

    def test_control_variant_repeats_the_live_proven_form(self):
        base = form_rows()["V1"]
        self.assertEqual(base["useRunner"], "false", "у формы L1 нет файла-обёртки")
        self.assertEqual(base["wd"], "''", "у формы L1 нет рабочего каталога действия")
        self.assertEqual(base["highest"], "false", "у формы L1 нет уровня запуска Highest")
        self.assertEqual(base["l1"], "true", "форма L1 несёт свой набор параметров задания")

    def test_control_redirect_stands_on_the_command_line(self):
        text = script_text()
        self.assertIn(
            "$argument = '/c ' + $Payload + ' > \"' + $outPath + '\" 2> \"' + $errPath + '\"'",
            text,
            "в контрольной форме перенаправление стоит на командной строке",
        )
        self.assertIn("$argument = '/c \"' + $runner + '\"'", text, "форма с обёрткой запускает файл")

    def test_working_directory_and_run_level_are_optional_and_off_by_default(self):
        text = script_text()
        self.assertIn(
            "$action = New-ScheduledTaskAction -Execute $cmdExe -Argument $argument\n",
            text,
            "по умолчанию действие создаётся без рабочего каталога",
        )
        self.assertIn("if ($WorkingDirectory) {", text)
        self.assertIn("-Execute $cmdExe -Argument $argument -WorkingDirectory $WorkingDirectory", text)
        self.assertIn(
            "$register = @{ TaskName = $taskName; Action = $action; User = $Account; Password = $plain; Force = $true }",
            text,
            "по умолчанию регистрация идёт без набора параметров и без уровня запуска",
        )
        self.assertIn("if ($UseL1Settings) { $register['Settings'] = $l1Settings }", text)
        self.assertIn("if ($HighestRunLevel) { $register['RunLevel'] = 'Highest' }", text)

    def test_l1_settings_set_names_its_three_values(self):
        text = script_text()
        self.assertIn(
            "New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries "
            "-ExecutionTimeLimit (New-TimeSpan -Minutes 5)",
            text,
            "набор параметров задания L1 назван по трём значениям, доказанным живьём",
        )

    def test_run_is_over_only_after_the_start(self):
        text = script_text()
        self.assertIn(
            "if ($state -eq 'Ready' -and $info -and $info.LastRunTime -ge $startedAt.AddSeconds(-2)) { break }",
            text,
            "задание Ready и до запуска: завершение подтверждается временем последнего запуска",
        )

    def test_matrix_stops_at_the_first_hang(self):
        text = script_text()
        control = text.index("$controlOk = ($result.verdict -eq 'ok')")
        stop = text.index("if ($result.verdict -eq 'hang') { $culprit = $form.label")
        self.assertLess(control, stop, "контроль воспроизведения проверяется до поиска виновника")
        self.assertIn("remaining variants are not run", text)
        self.assertIn("break }", text[stop:stop + 400], "после найденного виновника цикл прекращается")

    def test_password_never_reaches_a_file(self):
        text = script_text()
        self.assertIn("Read-Host -Prompt ('Password for ' + $Account) -AsSecureString", text)
        batch = text.split("'@echo off',", 1)[1].split(")", 1)[0]
        self.assertNotIn("$plain", batch, "пароль не попадает в файл-обёртку")
        self.assertNotIn("$Password", batch)
        self.assertIn("Password = $plain", text, "пароль уходит только в регистрацию задания")

    def test_report_carries_code_output_time_and_events(self):
        text = script_text()
        report = text[text.index("Write-Mf ($result.label + ' form="):]
        report = report[:report.index("\n")]
        for fact in (" code=", " out=", " secs=", " events201=", " events330=", " verdict="):
            self.assertIn(fact, report, "в отчёте варианта нет факта: " + fact)
        self.assertIn("out_text=", text, "в отчёте варианта есть строка вывода")

    def test_cleanup_removes_task_directory_and_rights(self):
        text = script_text()
        self.assertIn("Unregister-ScheduledTask -TaskName $taskName -Confirm:$false", text)
        self.assertIn("& $icacls $WorkPath /remove $Account", text)
        self.assertIn("Remove-Item -LiteralPath $WorkPath -Recurse -Force", text)


if __name__ == "__main__":
    unittest.main()
