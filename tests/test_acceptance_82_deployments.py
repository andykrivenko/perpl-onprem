"""Критерий W82-12 приёмки окна 8.2: прослойка процессов.

Проверки текстовые, по коду модуля и чек-листу: живой прогон идёт в окне FOK.
Смысл критерия — сверка постоянного сервера Prefect с манифестом узла, а не
доверие коду возврата шага регистрации установщика.
"""
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "installer" / "fok" / "modules" / "91-acceptance-82.ps1"
CHECKLIST = ROOT / "installer" / "fok" / "acceptance-8.2-checklist.json"


def module_text() -> str:
    return MODULE.read_text(encoding="utf-8-sig")


def part() -> str:
    text = module_text()
    head = text.index("# --- W82-12")
    return text[head:text.index("# --- Отчёт окна ---", head)]


def criterion() -> dict:
    data = json.loads(CHECKLIST.read_text(encoding="utf-8"))
    return next(c for c in data["criteria"] if c["id"] == "W82-12")


class TestDeploymentsCriterion(unittest.TestCase):
    def test_the_check_is_registered_once(self):
        self.assertEqual(module_text().count("$checks['W82-12']"), 1)

    def test_both_sides_come_from_one_tool(self):
        p = part()
        self.assertIn('" snapshot ', p)
        self.assertIn('" registered', p)
        self.assertIn('" pool ', p)
        self.assertIn("tools\\prefect-deployments.py", p)

    def test_pool_and_manifest_are_read_with_the_prefect_interpreter(self):
        p = part()
        self.assertIn("[string]$cfg.prefect.venv_dir", p)
        self.assertIn("Scripts\\python.exe", p)
        self.assertIn("Get-PerplPrefectClientEnv", p)

    def test_auth_travels_only_as_process_environment(self):
        p = part()
        for line in p.splitlines():
            if "-Arguments" in line:
                self.assertNotIn("AUTH_STRING", line, line.strip())
        self.assertIn("-Environment $client12.variables -Secret $client12.secret", p)

    def test_mismatches_have_their_own_codes(self):
        p = part()
        for code in (
            "manifest_absent",
            "deployments_tool_absent",
            "deployments_unreadable:",
            "deployment_absent:",
            "deployment_extra:",
            "deployment_pool_mismatch:",
            "schedule_absent:",
            "schedule_extra:",
            "worker_pool_absent:",
            "worker_pool_type:",
            "worker_pool_paused",
            "worker_offline:",
        ):
            self.assertIn(code, p, code)

    def test_manual_deployments_must_not_carry_a_schedule(self):
        p = part()
        self.assertIn("$wantCron.Count -eq 0 -and $haveCron.Count -gt 0", p)

    def test_an_offline_worker_is_red(self):
        p = part()
        self.assertIn("$online -lt 1", p)
        self.assertIn("*ONLINE*", p)


class TestChecklistMatches(unittest.TestCase):
    def test_criterion_is_in_the_machine_readable_checklist(self):
        crit = criterion()
        self.assertEqual(crit["status"], "ready")
        self.assertEqual(crit["evidence"], "state/install/fok-acceptance-8.2.json, checks.W82-12")

    def test_every_fail_code_of_the_checklist_is_implemented(self):
        p = part()
        for code in criterion()["fail_codes"]:
            self.assertIn(code.split(":", 1)[0], p, code)

    def test_checklist_counts_every_criterion(self):
        data = json.loads(CHECKLIST.read_text(encoding="utf-8"))
        self.assertEqual(data["criteria_count"], len(data["criteria"]))
        self.assertIn("W82-12", [c["id"] for c in data["criteria"]])

    def test_checklist_table_has_the_row(self):
        md = (ROOT / "installer" / "fok" / "acceptance-8.2-checklist.md").read_text(encoding="utf-8")
        rows = [ln for ln in md.splitlines() if ln.startswith("| W82-12 |")]
        self.assertEqual(len(rows), 1)
        self.assertIn("prefect.yaml", rows[0])


if __name__ == "__main__":
    unittest.main()
