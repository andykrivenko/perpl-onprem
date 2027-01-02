"""Красная приёмка не сносит рабочий стек (правка по аудиту 30.12.2026).

Invoke-PerplStep при падении откатывал всё созданное, и красная приёмка 8.2
уничтожала здоровый стек. Теперь шаг со свитчем -NoRollback (приёмки 90 и 91)
стек не трогает, а оркестратор ставит отдельный код возврата 3. Установочные
шаги 00-13 откатываются как прежде: это и то pinned здесь по коду.
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMMON = ROOT / "installer" / "fok" / "common.psm1"
ORCH = ROOT / "installer" / "fok" / "install-fok.ps1"
MODULES = ROOT / "installer" / "fok" / "modules"


def text(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig")


def step_wrapper() -> str:
    body = text(COMMON)
    head = body.index("function Invoke-PerplStep {")
    return body[head:body.index("function Get-PerplStackKeptOnFail", head)]


def orchestration_catch() -> str:
    lines = text(ORCH).splitlines()
    # Отступ не важен: цикл шагов оркестратора обёрнут в try/finally отметок прогона
    # (D64), поэтому ловушка шага живёт глубже. Ищем по содержимому строки.
    start = next(i for i, ln in enumerate(lines)
                 if ln.strip() == "} catch {" and "Ошибка до/внутри Invoke-PerplStep" in lines[i + 1])
    indent = len(lines[start]) - len(lines[start].lstrip())
    close = " " * indent + "}"
    end = next(i for i, ln in enumerate(lines[start:], start) if ln == close)
    return "\n".join(lines[start:end])


class TestWrapperKeepsStackForAcceptance(unittest.TestCase):
    def test_wrapper_has_no_rollback_switch(self):
        self.assertIn("[switch]$NoRollback", step_wrapper())

    def test_rollback_runs_only_without_the_switch(self):
        block = step_wrapper()
        self.assertIn("if ($NoRollback) {", block)
        kept = block.index("if ($NoRollback) {")
        self.assertIn("$script:StackKeptOnFail = $true", block[kept:])
        self.assertIn("} else {\n            Invoke-PerplRollbackAll", block[kept:])

    def test_flag_is_readable_by_the_orchestrator(self):
        self.assertIn("function Get-PerplStackKeptOnFail", text(COMMON))
        self.assertIn("Get-PerplStackKeptOnFail", text(COMMON).split("Export-ModuleMember", 1)[1])


class TestAcceptanceStepsUseIt(unittest.TestCase):
    def test_both_acceptance_modules_pass_the_switch(self):
        self.assertIn("Invoke-PerplStep -Name 'acceptance' -NoRollback -Body {", text(MODULES / "90-acceptance.ps1"))
        self.assertIn("Invoke-PerplStep -Name 'acceptance-82' -NoRollback -Body {", text(MODULES / "91-acceptance-82.ps1"))

    def test_install_steps_keep_rolling_back(self):
        # Шаги хранилища (D92) стоят после поднятого стека и по решению архитектора
        # идут с -NoRollback: откат снёс бы работающий узел из-за неудачного входа
        # или посева, а это недопустимо. Красный шаг здесь — остановка установки.
        users = []
        for path in sorted(MODULES.glob("*.ps1")):
            if "-NoRollback" in text(path):
                users.append(path.name)
        self.assertEqual(users, ["88-vault-project.ps1", "89-vault-seed.ps1",
                                 "90-acceptance.ps1", "91-acceptance-82.ps1"])

    def test_acceptance_writes_report_before_throwing(self):
        for name in ("90-acceptance.ps1", "91-acceptance-82.ps1"):
            block = text(MODULES / name)
            write = block.index("Set-Content -Path $reportPath")
            raise_ = block.index("throw ('приёмка")
            self.assertLess(write, raise_, name)


class TestOrchestratorExitCode(unittest.TestCase):
    def test_kept_stack_sets_its_own_code(self):
        block = orchestration_catch()
        kept = block.index("if (Get-PerplStackKeptOnFail) {")
        self.assertIn("$script:PerplFailCode = 3", block[kept:])
        rollback = block.index("Invoke-PerplRollbackAll")
        self.assertLess(kept, rollback, "ветка приёмки должна стоять до отката")

    def test_install_failure_still_rolls_back_with_code_one(self):
        block = orchestration_catch()
        self.assertIn("if ((Get-PerplPendingRollbackCount) -gt 0) { Invoke-PerplRollbackAll }", block)
        self.assertIn("$script:PerplFailCode = 1", block)

    def test_trap_exits_with_three_and_keeps_one_and_two(self):
        body = text(ORCH)
        self.assertIn("Приёмка красная, стек оставлен без отката", body)
        self.assertIn("exit 3", body)
        self.assertIn("exit 2", body)
        self.assertIn("exit 1", body)
        three = body.index("if ($script:PerplFailCode -eq 3) {")
        self.assertLess(three, body.index("if ($script:PerplFailCode -eq 2) {"))

    def test_codes_are_documented_in_the_header(self):
        body = text(ORCH)
        header = body[:body.index("$script:PerplFailCode = 0")]
        self.assertRegex(header, r"3 — красная приёмка")


if __name__ == "__main__":
    unittest.main()
