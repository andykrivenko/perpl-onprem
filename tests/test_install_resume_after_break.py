"""Оборванный прогон: отказ по имени вместо тихого возобновления (D64).

Откат и его стек живут в памяти процесса установки. После обрыва откатить
сделанное прежним прогоном нечем, а журнал помнит только факты шагов. Выбранный
путь — не переносить стек отката на диск (это переделка всех сорока регистраций
откатa), а машинно запретить возобновление оборванного прогона: установка
отказывает, называя шаг, службы стека на портах и путь восстановления. Иначе
повтор выходил кодом 2 на собственных портах с сообщением «порт занят».

Второе: списки отсутствующих значений и признак «движок без ключа» жили только
в переменных прогона. При возобновлении шаг 08 или 09 пропускается как зелёный,
и итоговое сообщение о них молчало. Теперь они читаются из журнала.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMMON = ROOT / "installer" / "fok" / "common.psm1"
ORCHESTRATOR = ROOT / "installer" / "fok" / "install-fok.ps1"
MODULES = ROOT / "installer" / "fok" / "modules"


def _common_text() -> str:
    return COMMON.read_bytes().decode("utf-8-sig")


def _orchestrator_text() -> str:
    return ORCHESTRATOR.read_bytes().decode("utf-8-sig")


def _pwsh() -> str | None:
    found = shutil.which("pwsh")
    if found:
        return found
    if Path("/tmp/pwsh/pwsh").exists():
        return str(Path("/tmp/pwsh/pwsh"))
    return None


def _run(body: str) -> str:
    pwsh = _pwsh()
    if pwsh is None:
        raise unittest.SkipTest("pwsh недоступен: поведение журнала не проверяется живьём")
    script = "$ErrorActionPreference = 'Stop'\n"
    script += f"Import-Module '{COMMON}' -Force\n"
    script += body
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "probe.ps1"
        path.write_text(script, encoding="utf-8")
        proc = subprocess.run(
            [pwsh, "-NoProfile", "-File", str(path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=180,
            check=False,
        )
    if proc.returncode != 0:
        raise AssertionError(f"pwsh вернул {proc.returncode}: {proc.stderr.strip()[:600]}")
    return proc.stdout


class InterruptedRunTests(unittest.TestCase):
    """Оборванный прогон виден по журналу, зелёный и красный — нет."""

    def test_a_step_started_without_a_result_is_the_interrupted_one(self) -> None:
        out = _run(
            "$d = Join-Path ([System.IO.Path]::GetTempPath()) ('j-' + [guid]::NewGuid().ToString('N'))\n"
            "Initialize-PerplInstaller -Root (Join-Path $d 'root') -JournalDir $d\n"
            "Write-PerplJournal -Event start -Step 'prefect'\n"
            "Write-Output ('s=' + [string](Get-PerplInterruptedStep))\n"
            "Remove-Item -Recurse -Force $d\n"
        )
        self.assertIn("s=prefect", out)

    def test_a_finished_step_is_not_interrupted(self) -> None:
        out = _run(
            "$d = Join-Path ([System.IO.Path]::GetTempPath()) ('j-' + [guid]::NewGuid().ToString('N'))\n"
            "Initialize-PerplInstaller -Root (Join-Path $d 'root') -JournalDir $d\n"
            "Write-PerplJournal -Event start -Step 'prefect'\n"
            "Write-PerplJournal -Event ok -Step 'prefect'\n"
            "Write-Output ('s=' + [string](Get-PerplInterruptedStep))\n"
            "Remove-Item -Recurse -Force $d\n"
        )
        self.assertIn("s=\n", out + "\n")

    def test_a_red_step_is_not_an_interrupted_run(self) -> None:
        out = _run(
            "$d = Join-Path ([System.IO.Path]::GetTempPath()) ('j-' + [guid]::NewGuid().ToString('N'))\n"
            "Initialize-PerplInstaller -Root (Join-Path $d 'root') -JournalDir $d\n"
            "Write-PerplJournal -Event start -Step 'bridge'\n"
            "Write-PerplJournal -Event fail -Step 'bridge' -Data @{ error = 'x' }\n"
            "Write-PerplJournal -Event rollback -Step 'rollback#0' -Data @{ result = 'ok' }\n"
            "Write-Output ('s=' + [string](Get-PerplInterruptedStep))\n"
            "Remove-Item -Recurse -Force $d\n"
        )
        self.assertIn("s=\n", out + "\n")


class UnfinishedRunTests(unittest.TestCase):
    """Незаконченный прогон виден по отметкам начала и конца, а не по следам шагов.

    Решение архитектора 01.01.2027: отказ на любом незаконченном прогоне. Откат
    живёт в памяти процесса установки, поэтому после любого обрыва — между шагами
    или внутри шага — откатить сделанное нечем.
    """

    def test_a_run_with_a_start_and_no_end_is_unfinished(self) -> None:
        out = _run(
            "$d = Join-Path ([System.IO.Path]::GetTempPath()) ('j-' + [guid]::NewGuid().ToString('N'))\n"
            "Initialize-PerplInstaller -Root (Join-Path $d 'root') -JournalDir $d\n"
            "Write-PerplJournal -Event run_start -Step 'install-fok'\n"
            "Write-Output ('u=' + [string](Test-PerplUnfinishedRun))\n"
            "Write-PerplJournal -Event run_end -Step 'install-fok'\n"
            "Write-Output ('u2=' + [string](Test-PerplUnfinishedRun))\n"
            "Remove-Item -Recurse -Force $d\n"
        )
        self.assertIn("u=True", out)
        self.assertIn("u2=False", out)

    def test_a_journal_without_markers_is_not_unfinished(self) -> None:
        out = _run(
            "$d = Join-Path ([System.IO.Path]::GetTempPath()) ('j-' + [guid]::NewGuid().ToString('N'))\n"
            "Initialize-PerplInstaller -Root (Join-Path $d 'root') -JournalDir $d\n"
            "Write-PerplJournal -Event start -Step 'prefect'\n"
            "Write-PerplJournal -Event ok -Step 'prefect'\n"
            "Write-Output ('u=' + [string](Test-PerplUnfinishedRun))\n"
            "Remove-Item -Recurse -Force $d\n"
        )
        self.assertIn("u=False", out)

    def test_the_last_run_decides_not_an_old_one(self) -> None:
        out = _run(
            "$d = Join-Path ([System.IO.Path]::GetTempPath()) ('j-' + [guid]::NewGuid().ToString('N'))\n"
            "Initialize-PerplInstaller -Root (Join-Path $d 'root') -JournalDir $d\n"
            "Write-PerplJournal -Event run_start -Step 'install-fok'\n"
            "Write-PerplJournal -Event run_end -Step 'install-fok'\n"
            "Write-Output ('u=' + [string](Test-PerplUnfinishedRun))\n"
            "Write-PerplJournal -Event run_start -Step 'install-fok'\n"
            "Write-Output ('u2=' + [string](Test-PerplUnfinishedRun))\n"
            "Remove-Item -Recurse -Force $d\n"
        )
        self.assertIn("u=False", out)
        self.assertIn("u2=True", out)

    def test_a_process_killed_between_steps_leaves_the_run_unfinished(self) -> None:
        child_dir = Path(tempfile.mkdtemp(prefix="kill-"))
        self.addCleanup(shutil.rmtree, child_dir, True)
        child = child_dir / "child.ps1"
        child.write_text(
            "param([string]$d)\n"
            "$ErrorActionPreference = 'Stop'\n"
            f"Import-Module '{COMMON}' -Force\n"
            "Initialize-PerplInstaller -Root (Join-Path $d 'root') -JournalDir $d\n"
            "Write-PerplJournal -Event start -Step 'prefect'\n"
            "Write-PerplJournal -Event ok -Step 'prefect'\n"
            "Write-PerplJournal -Event run_start -Step 'install-fok'\n"
            "[System.Diagnostics.Process]::GetCurrentProcess().Kill()\n",
            encoding="utf-8",
        )
        out = _run(
            f"$d = Join-Path ([System.IO.Path]::GetTempPath()) ('j-' + [guid]::NewGuid().ToString('N'))\n"
            "New-Item -ItemType Directory -Path $d -Force | Out-Null\n"
            "$pwshPath = (Get-Process -Id $PID).Path\n"
            f"$null = & $pwshPath -NoProfile -File '{child}' $d\n"
            "Initialize-PerplInstaller -Root (Join-Path $d 'root') -JournalDir $d\n"
            "Write-Output ('i=' + [string](Get-PerplInterruptedStep))\n"
            "Write-Output ('u=' + [string](Test-PerplUnfinishedRun))\n"
            "Remove-Item -Recurse -Force $d\n"
        )
        # Шаг зелёный: следов оборванного шага нет, и прежняя проверка молчала.
        self.assertIn("i=\n", out + "\n")
        self.assertIn("u=True", out)


class RunSettledTests(unittest.TestCase):
    """Конец прогона пишется только на осознанном выходе (D71).

    Мягкая остановка — PowerShell.Stop, Ctrl+C, остановка конвейера — исполняет
    finally, но пропускает catch. Поэтому безусловная отметка конца врала: откат не
    выполнялся, а журнал говорил «прогон закончен», и следующий запуск считал шаги
    сделанными. Отметка ставится флагом $runSettled, а он поднимается только там,
    где прогон действительно доведён до конца: успех цикла шагов, откат без единой
    ошибки и красная приёмка с сохранённым стеком.
    """

    def test_the_run_is_settled_only_after_deliberate_exits(self) -> None:
        text = _orchestrator_text()
        self.assertIn("$runSettled = $false", text)
        self.assertLess(
            text.index("$runSettled = $false"),
            text.index("try {\n    foreach ($mod in $modules)"),
            "флаг обязан быть сброшен до входа в цикл шагов",
        )
        self.assertEqual(
            text.count("$runSettled = $true"), 3,
            "флаг поднимается ровно на трёх осознанных выходах: успех, чистый откат, сохранённый стек",
        )
        tail = text[text.index("} finally {"):]
        self.assertIn("if ($runSettled) {", tail, "конец прогона обязан зависеть от флага")
        self.assertLess(
            tail.index("if ($runSettled) {"),
            tail.index("Write-PerplJournal -Event run_end -Step 'install-fok'"),
            "отметка конца пишется только внутри проверки флага",
        )

    def test_the_success_path_marks_the_run_settled(self) -> None:
        text = _orchestrator_text()
        after_throw = text.rindex('throw "модуль $mod упал')
        before_finally = text.index("} finally {")
        settled = text.index("$runSettled = $true", after_throw)
        self.assertLess(settled, before_finally, "успех цикла шагов поднимает флаг до finally")

    def test_the_kept_stack_path_marks_the_run_settled(self) -> None:
        text = _orchestrator_text()
        kept = text.index("if (Get-PerplStackKeptOnFail) {")
        code3 = text.index("$script:PerplFailCode = 3", kept)
        settled = text.index("$runSettled = $true", kept)
        self.assertLess(settled, code3, "красная приёмка с сохранённым стеком — осознанный выход")

    def test_the_clean_rollback_marks_the_run_settled(self) -> None:
        text = _orchestrator_text()
        rollback = text.index("Get-PerplRollbackFailureCount")
        code1 = text.index("$script:PerplFailCode = 1", rollback)
        settled = text.index("$runSettled = $true", rollback)
        self.assertLess(settled, code1, "чистый откат — осознанный выход, флаг поднимается рядом")

    def test_a_soft_stop_skips_catch_and_leaves_the_run_unfinished(self) -> None:
        # Живая проба семантики, на которую опирается правило: остановка конвейера
        # исполняет finally, но не catch. Журнал при этом обязан остаться без конца
        # прогона, иначе следующий запуск считал бы оборванный прогон законченным.
        work = Path(tempfile.mkdtemp(prefix="soft-stop-"))
        self.addCleanup(shutil.rmtree, work, True)
        child = work / "child.ps1"
        child.write_text(
            f"Import-Module '{COMMON}' -Force\n"
            f"Initialize-PerplInstaller -Root '{work}' -JournalDir '{work}'\n"
            "Write-PerplJournal -Event run_start -Step 'install-fok'\n"
            "$runSettled = $false\n"
            "try {\n"
            "    Start-Sleep -Seconds 30\n"
            "} catch {\n"
            "    Write-PerplJournal -Event fail -Step 'step' -Data @{ error = $_.Exception.Message }\n"
            "} finally {\n"
            "    if ($runSettled) { Write-PerplJournal -Event run_end -Step 'install-fok' }\n"
            "}\n",
            encoding="utf-8",
        )
        out = _run(
            f"$c = '{child}'\n"
            f"$d = '{work}'\n"
            "$ps = [powershell]::Create()\n"
            "$null = $ps.AddScript((Get-Content -Raw -LiteralPath $c))\n"
            "$null = $ps.BeginInvoke()\n"
            "Start-Sleep -Milliseconds 1500\n"
            "$ps.Stop()\n"
            "$ps.Dispose()\n"
            "Initialize-PerplInstaller -Root $d -JournalDir $d\n"
            "$events = @(Get-Content -LiteralPath (Join-Path $d 'install-journal.jsonl') | ForEach-Object { ($_ | ConvertFrom-Json).event })\n"
            "Write-Output ('events=' + ($events -join ','))\n"
            "Write-Output ('u=' + [string](Test-PerplUnfinishedRun))\n"
        )
        self.assertIn("run_start", out)
        self.assertNotIn("fail", out, "мягкая остановка не попадает в catch")
        self.assertNotIn("run_end", out, "конец прогона не пишется при мягкой остановке")
        self.assertIn("u=True", out, "прогон остаётся незаконченным")


class RunMarkerTests(unittest.TestCase):
    """Оркестратор ставит отметки прогона и отказывает незаконченному прогону."""

    def test_the_orchestrator_marks_the_run_start_and_end(self) -> None:
        text = _orchestrator_text()
        self.assertIn("Write-PerplJournal -Event run_start -Step 'install-fok'", text)
        self.assertIn("Write-PerplJournal -Event run_end -Step 'install-fok'", text)
        main_loop = text.index("foreach ($mod in $modules)", text.index("модули не найдены"))
        self.assertLess(
            text.index("Write-PerplJournal -Event run_start"),
            main_loop,
            "отметка начала обязана стоять до первого шага",
        )

    def test_the_end_marker_is_written_on_every_deliberate_exit(self) -> None:
        text = _orchestrator_text()
        block = text[text.index("Write-PerplJournal -Event run_start"):text.index("$absentMarkers =")]
        self.assertIn("finally {", block, "конец прогона пишется и на отказе шага")
        self.assertIn("Write-PerplJournal -Event run_end -Step 'install-fok'", block)

    def test_the_run_refusal_names_recovery_without_keep_state(self) -> None:
        text = _orchestrator_text()
        self.assertIn("прогон установки не закончен", text)
        self.assertIn("Восстановление: снять установку (uninstall-fok.ps1 без -KeepState) и поставить заново", text)

    def test_the_run_refusal_precedes_the_port_check(self) -> None:
        text = _orchestrator_text()
        self.assertLess(
            text.index("Test-PerplUnfinishedRun"),
            text.index("Assert-PerplPortFree -Port ([int]$cp)"),
            "отказ незаконченному прогону обязан стоять до проверки портов",
        )


class MissingValuesSurviveResumeTests(unittest.TestCase):
    """Списки отсутствующих значений и признак без ключа читаются из журнала."""

    def test_absent_optional_markers_are_read_back_from_the_journal(self) -> None:
        out = _run(
            "$d = Join-Path ([System.IO.Path]::GetTempPath()) ('j-' + [guid]::NewGuid().ToString('N'))\n"
            "Initialize-PerplInstaller -Root (Join-Path $d 'root') -JournalDir $d\n"
            "Write-PerplJournal -Event info -Step 'prefect' -Data @{ absent_optional = @('perpl-prefect:FOO') }\n"
            "Write-PerplJournal -Event info -Step 'engine' -Data @{ absent_optional = @('perpl-engine:BAR') }\n"
            "Write-Output ('l=' + ((Get-PerplRecordedList -Field 'absent_optional') -join ','))\n"
            "Remove-Item -Recurse -Force $d\n"
        )
        self.assertIn("l=perpl-prefect:FOO,perpl-engine:BAR", out)

    def test_absent_optional_markers_without_a_record_stay_empty(self) -> None:
        out = _run(
            "$d = Join-Path ([System.IO.Path]::GetTempPath()) ('j-' + [guid]::NewGuid().ToString('N'))\n"
            "Initialize-PerplInstaller -Root (Join-Path $d 'root') -JournalDir $d\n"
            "Write-Output ('l=' + ((Get-PerplRecordedList -Field 'absent_optional') -join ','))\n"
            "Remove-Item -Recurse -Force $d\n"
        )
        self.assertIn("l=\n", out + "\n")

    def test_engine_without_a_model_key_is_read_back_from_the_journal(self) -> None:
        out = _run(
            "$d = Join-Path ([System.IO.Path]::GetTempPath()) ('j-' + [guid]::NewGuid().ToString('N'))\n"
            "Initialize-PerplInstaller -Root (Join-Path $d 'root') -JournalDir $d\n"
            "Write-Output ('m=' + [string](Get-PerplRecordedEngineModelWithoutKey))\n"
            "Write-PerplJournal -Event info -Step 'engine' -Data @{ model_alive = $false }\n"
            "Write-Output ('m2=' + [string](Get-PerplRecordedEngineModelWithoutKey))\n"
            "Remove-Item -Recurse -Force $d\n"
        )
        self.assertIn("m=False", out)
        self.assertIn("m2=True", out)


class OrchestratorRefusalTests(unittest.TestCase):
    """Установка отказывает по имени и называет путь восстановления."""

    def test_the_refusal_names_the_step_and_the_recovery_path(self) -> None:
        text = _orchestrator_text()
        self.assertIn("$interruptedStep = Get-PerplInterruptedStep", text)
        self.assertIn("прогон установки оборван посреди шага", text)
        self.assertIn("Восстановление: снять установку (uninstall-fok.ps1 без -KeepState) и поставить заново", text)
        self.assertIn("Fail-BeforeStart ('прогон установки оборван", text)

    def test_the_refusal_names_the_services_holding_the_ports(self) -> None:
        text = _orchestrator_text()
        self.assertIn("Get-PerplStackPortHolders -Ports @($cfg.ports_check)", text)
        self.assertIn("Порты стека сейчас ", text)

    def test_the_refusal_precedes_the_port_check(self) -> None:
        text = _orchestrator_text()
        self.assertLess(
            text.index("$interruptedStep = Get-PerplInterruptedStep"),
            text.index("Assert-PerplPortFree -Port ([int]$cp)"),
            "отказ после проверки портов снова даст код 2 на собственных портах",
        )

    def test_the_semantics_are_documented_in_the_orchestrator_header(self) -> None:
        text = _orchestrator_text()
        self.assertIn("незаконченный прогон", text)
        self.assertIn("после любого обрыва", text)
        self.assertIn("run_start", text)

    def test_the_final_report_reads_the_journal(self) -> None:
        text = _orchestrator_text()
        self.assertIn("Get-PerplRecordedList -Field 'absent_optional'", text)
        self.assertIn("Get-PerplRecordedEngineModelWithoutKey", text)


class JournalRecordsTheListsTests(unittest.TestCase):
    """Шаги 08 и 09 пишут список отсутствующих значений в журнал."""

    def test_prefect_step_records_its_absent_markers(self) -> None:
        text = (MODULES / "08-prefect.ps1").read_bytes().decode("ascii")
        self.assertIn("Write-PerplJournal -Event info -Step 'prefect' -Data @{ absent_optional = @($absentOptional) }", text)

    def test_engine_step_records_its_absent_markers(self) -> None:
        text = (MODULES / "09-engine.ps1").read_bytes().decode("utf-8-sig")
        self.assertIn("Write-PerplJournal -Event info -Step 'engine' -Data @{ absent_optional = @($absentOptional) }", text)


class CommonExportsTests(unittest.TestCase):
    """Новые функции объявлены к экспорту: их зовёт оркестратор."""

    def test_new_functions_are_exported(self) -> None:
        text = _common_text()
        exported = text.split("Export-ModuleMember")[1]
        for name in (
            "Get-PerplInterruptedStep",
            "Test-PerplUnfinishedRun",
            "Get-PerplStackPortHolders",
            "Get-PerplRecordedList",
            "Get-PerplRecordedEngineModelWithoutKey",
        ):
            self.assertIn(name, exported, name)


if __name__ == "__main__":
    unittest.main()
