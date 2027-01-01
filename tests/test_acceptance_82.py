"""Приёмка окна 8.2: модуль 91-acceptance-82.ps1 собран по чек-листу ревизии 4.

Проверки текстовые, по коду модуля: набор критериев, коды отказа из чек-листа,
эталон профиля essential из запиненного продукта, отсутствие печати секретов и
прямой вызов пробы ключа скриптом, а не через prefect-деплой.
"""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "installer" / "fok" / "modules" / "91-acceptance-82.ps1"
CHECKLIST = ROOT / "installer" / "fok" / "acceptance-8.2-checklist.json"
ORCH = ROOT / "installer" / "fok" / "install-fok.ps1"
COMMON = ROOT / "installer" / "fok" / "common.psm1"


def module_text() -> str:
    return MODULE.read_text(encoding="utf-8-sig")


def checklist() -> dict:
    return json.loads(CHECKLIST.read_text(encoding="utf-8"))


class TestModuleShape(unittest.TestCase):
    def test_module_exists_and_is_one_step(self):
        text = module_text()
        self.assertEqual(text.count("Invoke-PerplStep -Name 'acceptance-82'"), 1)

    def test_module_is_wired_after_window_8_1(self):
        text = ORCH.read_text(encoding="utf-8-sig")
        block = text.split("$modules = @(", 1)[1].split("\n)", 1)[0]
        names = re.findall(r"'modules\\([^']+)'", block)
        self.assertEqual(names[-1], "91-acceptance-82.ps1")
        self.assertLess(names.index("90-acceptance.ps1"), names.index("91-acceptance-82.ps1"))

    def test_all_thirteen_criteria_have_a_check_entry(self):
        # Правка класса (i) по слову архитектора: задача М, пункт (г) добавляет
        # критерий W82-12 (прослойка процессов), задача Н, пункт (в) — W82-13
        # (схема базы хранилища), поэтому счёт и обход выросли с одиннадцати до
        # тринадцати. Оба пункта перечислены в описании PR.
        text = module_text()
        for i in range(1, 14):
            key = "W82-%02d" % i
            self.assertEqual(text.count("$checks['%s']" % key), 1, key)
        self.assertEqual(len(checklist()["criteria"]), 13)

    def test_every_checklist_fail_code_is_used(self):
        text = module_text()
        missing = []
        for crit in checklist()["criteria"]:
            for code in crit["fail_codes"]:
                head = code.split(":", 1)[0]
                if head not in text:
                    missing.append(head)
        self.assertEqual(missing, [], "коды отказа чек-листа не реализованы в модуле")

    def test_report_goes_to_state_install(self):
        text = module_text()
        self.assertIn("state\\install\\fok-acceptance-8.2.json", text)
        self.assertIn("$report | ConvertTo-Json", text)


class TestEssentialProfile(unittest.TestCase):
    def test_essential_list_has_twenty_five_names(self):
        text = module_text()
        block = text.split("$essential = @(", 1)[1].split(")", 1)[0]
        names = re.findall(r"'(opencode_[a-z_]+)'", block)
        self.assertEqual(len(names), 25)
        self.assertEqual(len(set(names)), 25)

    def test_essential_list_carries_no_shell_or_file_tools(self):
        text = module_text()
        block = text.split("$essential = @(", 1)[1].split(")", 1)[0]
        for bad in ("shell", "exec", "bash", "powershell", "file_", "find_", "write", "edit"):
            self.assertNotIn(bad, block, "в эталоне essential оказался запрещённый инструмент")

    def test_comparison_is_two_sided(self):
        text = module_text()
        self.assertIn("tool_outside_profile:", text)
        self.assertIn("tool_missing_from_profile:", text)
        outside = text.index("tool_outside_profile:")
        missing = text.index("tool_missing_from_profile:")
        self.assertLess(outside, missing, "лишнее имя проверяется до недостающего — порядок отчёта")

    def test_baseline_artifact_path_comes_from_config(self):
        text = module_text()
        self.assertIn("$cfg.artifacts.essential_tools", text)
        self.assertNotIn("state\\ops\\fok-essential-tools.json", text,
                         "путь артефакта не должен дублироваться литералом")

    def test_baseline_written_even_when_list_differs(self):
        text = module_text()
        block = text.split("if ($liveTools.Count -gt 0)", 1)[1]
        self.assertIn("ConvertTo-Json -Depth 4 | Set-Content -Path $baseFile", block)


class TestBridgeInputs(unittest.TestCase):
    def test_path_is_taken_from_config_not_memory(self):
        text = module_text()
        self.assertIn("$cfg.bridge.path", text)
        self.assertIn("path_not_from_config", text)

    def test_bridge_port_comes_from_config_service(self):
        text = module_text()
        self.assertIn("$s.name -eq 'perpl-bridge' -and $s.port", text)
        self.assertNotIn("$port = 8099", text, "порт не должен подставляться из кода")
        self.assertNotIn("bridge_port_from_code", text)

    def test_all_nine_targets_come_from_config(self):
        text = module_text()
        self.assertIn("$expectedNames = @(", text)
        self.assertIn("$f1 += ('svc_absent:' + $n)", text)
        self.assertNotIn("$targets += @{ name = 'perpl-ngrok-bridge'", text)

    def test_public_address_comes_from_artifact(self):
        text = module_text()
        self.assertIn("$cfg.artifacts.public_endpoint", text)
        self.assertIn("address=", text)
        self.assertIn("port=", text)


class TestSecretHygiene(unittest.TestCase):
    def test_token_comes_from_vault_by_config_name(self):
        text = module_text()
        self.assertIn("$cfg.secrets.bridge_token", text)
        self.assertIn("Read-PerplSecretValue -Name $Name", text)

    def test_no_secret_is_printed_into_report(self):
        text = module_text()
        leak_lines = [ln for ln in text.splitlines()
                      if "$report" in ln and ("$token" in ln or "$pw" in ln)]
        self.assertEqual(leak_lines, [])

    def test_leak_probe_checks_held_values_and_key_shape(self):
        text = module_text()
        self.assertIn("function Test-Perpl82Leak", text)
        self.assertIn("sk-[A-Za-z0-9]{16,}", text)
        self.assertIn("$Text.Contains($s)", text)
        self.assertIn("probe_prints_secret", text)

    def test_probe_password_is_a_secure_string(self):
        text = module_text()
        self.assertIn("ConvertTo-SecureString $pw -AsPlainText -Force", text)
        self.assertIn("PERPL_SVC_PASSWORD", text)
        self.assertIn("System.Security.SecureString", text)


class TestKeyProbeRun(unittest.TestCase):
    def test_probe_is_run_as_script_not_deployment(self):
        text = module_text()
        self.assertIn("catalog\\perpl-key-probe\\flow.py", text)
        for bad in ("prefect deploy", "flow.serve", "flow.deploy", "prefect deployment"):
            self.assertNotIn(bad, text)

    def test_probe_runs_under_service_account(self):
        text = module_text()
        self.assertIn("-UserName 'perpl_svc'", text)
        # Запуск с учётными данными из session 0 падает 0xC0000142 STATUS_DLL_INIT_FAILED
        # у любой учётки (живой прогон FOK 31.12.2026), поэтому процесс идёт разовым
        # заданием планировщика от той же учётки с её паролем.
        register = [ln for ln in text.splitlines() if "Register-ScheduledTask -TaskName $taskName -Action $action" in ln]
        self.assertEqual(len(register), 1, register)
        for part in ("-Settings $l1Settings", "-User $UserName", "-Password $plain"):
            self.assertIn(part, register[0], "в регистрации задания нет " + part)
        self.assertNotIn("$psi.UserName = $UserName", text, "запуск с учётными данными из session 0 не работает")

    def test_probe_python_comes_from_prefect_venv(self):
        text = module_text()
        self.assertIn("$cfg.prefect.venv_dir", text)
        self.assertIn("Scripts\\python.exe", text)

    def test_owner_login_and_breakage_are_told_apart(self):
        text = module_text()
        self.assertIn("owner_vault_login_absent", text)
        self.assertIn("probe_failed:", text)
        owner = text.index("owner_vault_login_absent")
        failed = text.index("probe_failed:")
        self.assertLess(failed, owner, "поломка проверяется до отсутствия входа владельца")



class TestKeyProbeScheduledTask(unittest.TestCase):
    """Запуск пробы разовым заданием планировщика (живой дефект FOK 31.12.2026).

    Запуск с учётными данными из задания планировщика в session 0 падает
    0xC0000142 STATUS_DLL_INIT_FAILED у любой учётки, включая администратора.
    Рабочий механизм, сверенный живым прогоном: разовое задание от целевой учётки
    с паролем плюс право SeBatchLogonRight; без права планировщик отказывает
    0x80070569 до старта задания.
    """

    def block(self) -> str:
        text = module_text()
        self.assertIn("function Invoke-Perpl82AsAccount {", text)
        return text.split("function Invoke-Perpl82AsAccount {", 1)[1].split("# --- Цели окна ---", 1)[0]

    def register_line(self) -> str:
        lines = [ln for ln in self.block().splitlines() if "Register-ScheduledTask -TaskName $taskName -Action $action" in ln]
        self.assertEqual(len(lines), 1, lines)
        return lines[0]

    def test_run_is_a_scheduled_task_with_the_account_password(self):
        b = self.block()
        line = self.register_line()
        self.assertIn("-User $UserName", line)
        self.assertIn("-Password $plain", line)
        self.assertNotIn("$psi.UserName", b, "запуск от учётки через StartInfo в session 0 не работает")
        self.assertNotIn("ProcessStartInfo", b)

    def test_batch_logon_right_is_checked_before_the_task(self):
        b = self.block()
        self.assertIn("if (-not (Test-Perpl82BatchLogonRight -Sid $sid)) {", b)
        self.assertIn("provisioning fault", b)
        self.assertLess(b.index("Test-Perpl82BatchLogonRight -Sid $sid"), b.index("Register-ScheduledTask"),
                        "право проверяется до создания задания")

    def test_right_check_reads_the_policy_without_changing_it(self):
        text = module_text()
        helper = text.split("function Test-Perpl82BatchLogonRight {", 1)[1].split("# Запуск процесса от служебной учётки", 1)[0]
        # Своего цикла чтения приёмка не держит: она зовёт общий помощник правки политики
        # в режиме чтения, и политика при этом не переписывается.
        self.assertIn(
            "Invoke-PerplUserRightPolicy -Right 'SeBatchLogonRight' -Sid $Sid -Mode read -ExportTimeoutSec 120",
            helper, "приёмка 8.2 не зовёт общий цикл права в режиме чтения")
        self.assertNotIn("/export /cfg", helper, "у приёмки снова свой цикл выгрузки политики")
        self.assertNotIn("/configure", helper, "проверка права политику не меняет")
        common = COMMON.read_text(encoding="utf-8-sig")
        cycle = common.split("function Invoke-PerplUserRightPolicy {", 1)[1].split("\nfunction ", 1)[0]
        read_answer = "if ($Mode -eq 'read') { return @{ result = $(if ($present) { 'present' } else { 'absent' }); entries = $entries.Count } }"
        self.assertIn(read_answer, cycle, "чтение не отвечает до применения политики")
        self.assertLess(cycle.index(read_answer), cycle.index("/configure /db"),
                        "чтение политики доходит до применения: проверка переписала бы настройку узла")

    def test_password_never_goes_to_the_command_line(self):
        b = self.block()
        argument = [ln for ln in b.splitlines() if "$argument = " in ln]
        self.assertEqual(len(argument), 1, argument)
        self.assertNotIn("$plain", argument[0], "пароль не попадает в аргумент задания")
        self.assertNotIn("$Password", argument[0])
        self.assertIn("$cred.GetNetworkCredential().Password", b)
        self.assertIn("-Password $plain", self.register_line())

    def test_timeout_stops_the_task_and_keeps_the_shape(self):
        b = self.block()
        self.assertIn("Stop-ScheduledTask -TaskName $taskName", b)
        self.assertIn("return @{ code = $code; stdout = $stdout; stderr = $stderr; timeout = $timeout }", b)

    def test_task_and_temp_files_are_removed(self):
        b = self.block()
        self.assertIn("Unregister-ScheduledTask -TaskName $taskName -Confirm:$false", b)
        self.assertIn("Remove-Item -Path $work -Recurse -Force", b)

    def test_work_directory_is_not_taken_from_the_installer_profile(self):
        """Каталог задания не берётся из TEMP установщика: это его профиль, а задание идёт
        от служебной учётки, у которой нет прохода по чужому профилю (живой FOK 31.12.2026:
        обёртка не завершилась за 120 с, событие 201 с 0x8007010B)."""
        b = self.block()
        self.assertIn("$workRoot = Join-Path $script:Root 'state\\ops'", b)
        self.assertIn("$work = Join-Path $workRoot ('perpl-w82-11-' + $tag)", b)
        self.assertNotIn("$env:TEMP ('perpl-w82-11-'", b,
                         "рабочий каталог задания не берётся из TEMP установщика: это чужой профиль")

    def test_the_account_gets_rights_on_the_whole_path(self):
        """Права выдаются на весь путь: проход по каждому родителю и запись в каталог вывода.
        Права только на сам каталог не помогают, если родитель недоступен."""
        b = self.block()
        self.assertIn("foreach ($p in @($script:Root, (Join-Path $script:Root 'state'), $workRoot)) {", b)
        self.assertIn("/grant \"' + $UserName + ':(X)\"", b)
        self.assertIn("/grant \"' + $UserName + ':(OI)(CI)M\"", b)
        self.assertLess(b.index("/grant \"' + $UserName + ':(X)\""), b.index("/grant \"' + $UserName + ':(OI)(CI)M\""),
                        "проход по пути выдаётся до записи в каталог вывода")

    def test_the_task_has_no_runner_file(self):
        """Файл-обёртка выбрасывается целиком: матрица 31.12.2026 показала его нестабильность
        (255 без вывода в изоляции, зависание в сочетании), а форма без обёртки прошла
        четыре раза кодом 0 за 7-8 с."""
        b = self.block()
        self.assertNotIn("run.cmd", b)
        self.assertNotIn("$runnerText", b)
        self.assertNotIn("Set-Content", b)

    def test_the_redirect_stands_in_the_cmd_argument(self):
        """Форма L1: перенаправление стоит прямо в аргументе cmd.exe, как в доказанной живьём."""
        b = self.block()
        self.assertIn("$argument = '/c \"\"' + $FilePath + '\" ' + $Arguments + ' > \"' + $outFile + '\" 2> \"' + $errFile + '\"\"'", b)
        self.assertIn("-Execute (Join-Path $env:SystemRoot 'System32\\cmd.exe') -Argument $argument", b)

    def test_the_settings_set_names_the_three_proven_values(self):
        b = self.block()
        self.assertIn("New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 5)", b)
        self.assertIn("-Settings $l1Settings", self.register_line())

    def test_no_run_level_and_no_action_working_directory(self):
        """Форма L1 не задаёт ни уровень запуска, ни рабочий каталог действия, и параметр
        рабочего каталога снят: проба называет абсолютные пути сама."""
        b = self.block()
        self.assertNotIn("-RunLevel", b)
        self.assertNotIn("[string]$WorkingDirectory", b)
        action = [ln for ln in b.splitlines() if "New-ScheduledTaskAction" in ln]
        self.assertEqual(len(action), 1, action)
        self.assertNotIn("-WorkingDirectory", action[0], "рабочий каталог действия в форме L1 не задаётся")


class TestConfigTargets(unittest.TestCase):
    """Целевая картина окна живёт в конфигурации, а не в модуле."""

    def config(self) -> dict:
        return json.loads((ROOT / "config" / "example.json").read_text(encoding="utf-8"))

    def schema(self) -> dict:
        return json.loads((ROOT / "config" / "schema.json").read_text(encoding="utf-8"))

    def test_bridge_path_is_declared_in_config_and_schema(self):
        self.assertEqual(self.config()["bridge"]["path"], "/mcp")
        self.assertIn("bridge", self.schema()["properties"])
        self.assertIn("path", self.schema()["properties"]["bridge"]["properties"])

    def test_ten_window_services_are_declared_in_config(self):
        names = [s["name"] for s in self.config()["services"]]
        self.assertEqual(len(names), 10, names)
        self.assertIn("perpl-ngrok-bridge", names)
        self.assertIn("perpl-limit", names)
        by_name = {s["name"]: s["account"] for s in self.config()["services"]}
        self.assertEqual(by_name["perpl-ngrok-bridge"], "perpl_svc")
        self.assertEqual(by_name["perpl-limit"], "perpl_svc")

    def test_limiter_and_bridge_hold_their_own_ports(self):
        # Решение архитектора 30.12.2026 (задача И): ограничитель входит в состав
        # FOK и стоит впереди моста, поэтому 8099 держит он, а мост переехал на
        # 8100 своей же записью в конфигурации — порядок донора laptop_2.
        by_name = {s["name"]: s for s in self.config()["services"]}
        self.assertEqual(by_name["perpl-limit"]["port"], 8099)
        self.assertEqual(by_name["perpl-bridge"]["port"], 8100)



class TestDependencyChain(unittest.TestCase):
    """Цепочка порядка старта: один источник — конфигурация установщика.

    Находка аудита CODE 1: приёмка ждала цепочку девяти служб, установщик её не
    строил, а замок донора цепочку не несёт (в нём только Postgres -> RPCSS).
    Решение архитектора 30.12.2026: depend_on в конфигурации, установщик
    применяет его, приёмка сверяет живой снимок с ним же.
    """

    EXPECTED = {
        "AgentSecretsPostgres": ["RPCSS"],
        "AgentSecretsApi": ["AgentSecretsPostgres"],
        "AgentSecretsOpaque": ["AgentSecretsPostgres"],
        "AgentSecretsKeychain": ["AgentSecretsApi", "AgentSecretsOpaque"],
        "perpl-engine": ["AgentSecretsKeychain"],
        "perpl-bridge": ["perpl-engine"],
        "perpl-limit": [],
        "perpl-prefect": ["perpl-bridge"],
        "perpl-worker": ["perpl-bridge"],
        "perpl-ngrok-bridge": ["perpl-bridge"],
    }

    def config(self) -> dict:
        return json.loads((ROOT / "config" / "example.json").read_text(encoding="utf-8"))

    def schema(self) -> dict:
        return json.loads((ROOT / "config" / "schema.json").read_text(encoding="utf-8"))

    def test_every_service_declares_the_chain(self):
        declared = {s["name"]: s.get("depend_on") for s in self.config()["services"]}
        self.assertEqual(declared, self.EXPECTED)

    def test_schema_declares_depend_on(self):
        item = self.schema()["properties"]["services"]["items"]["properties"]["depend_on"]
        self.assertEqual(item["type"], "array")
        self.assertEqual(item["items"]["type"], "string")

    def test_acceptance_reads_the_chain_from_config(self):
        text = module_text()
        # Ожидание берётся из того же поля, что применяет установщик.
        self.assertIn("$declared.depend_on", text)
        self.assertIn("$targetDeps[$n] = $want", text)
        # Жёсткой цепочки в модуле больше нет.
        self.assertNotIn("'AgentSecretsKeychain'   = @('AgentSecretsApi', 'AgentSecretsOpaque')", text)
        # Особый путь туннеля снят, пометка о дизайне осталась.
        self.assertNotIn("if (-not ($live -contains 'perpl-bridge'))", text)
        self.assertIn("dependency_tunnel_note", text)
class TestToolCallIsProvenLive(unittest.TestCase):
    """W82-05: живой вызов обязан доказать живой движок, а не просто ответ.

    Мост при мёртвом движке отвечает обычным текстом «Server: UNREACHABLE»
    с result.isError=false (пятый блокер P4E, 30.12.2026). Поэтому зелёный —
    только при трёх условиях вместе: нет json.error, isError не true, в тексте
    ответа есть «Server: healthy». Два ответа моста ниже — фикстуры обоих
    исходов; проверки идут утверждениями, а не логами.
    """

    HEALTHY = {
        "jsonrpc": "2.0",
        "id": 3,
        "result": {
            "content": [{"type": "text", "text": "Server: healthy\nVersion: 1.18.4"}],
            "isError": False,
        },
    }
    UNREACHABLE = {
        "jsonrpc": "2.0",
        "id": 3,
        "result": {"content": [{"type": "text", "text": "Server: UNREACHABLE"}], "isError": False},
    }
    EMPTY = {"jsonrpc": "2.0", "id": 3, "result": {"content": [{"type": "text", "text": ""}], "isError": False}}
    ERROR_STATE = {
        "jsonrpc": "2.0",
        "id": 3,
        "result": {"content": [{"type": "text", "text": "Server: healthy"}], "isError": True},
    }

    @staticmethod
    def verdict(answer: dict) -> str:
        """Модель правила из модуля 91-acceptance-82.ps1, блок tools/call."""
        if answer.get("error"):
            return "tool_call_failed"
        result = answer.get("result") or {}
        if result.get("isError") is True:
            return "tool_call_error_state"
        text = "\n".join(
            str(part.get("text")) for part in (result.get("content") or []) if part.get("text") is not None
        )
        if not text.strip():
            return "tool_call_unexpected_answer"
        if re.search(r"Server:\s*healthy", text) is None:
            return "tool_call_unexpected_answer"
        return "green"

    def test_healthy_bridge_answer_is_green(self):
        self.assertEqual(self.verdict(self.HEALTHY), "green", "живой движок обязан давать зелёный")

    def test_unreachable_bridge_answer_is_red(self):
        self.assertEqual(
            self.verdict(self.UNREACHABLE),
            "tool_call_unexpected_answer",
            "текст Server: UNREACHABLE обязан быть красным, это и был ложный зелёный",
        )

    def test_empty_answer_is_red(self):
        self.assertEqual(self.verdict(self.EMPTY), "tool_call_unexpected_answer")

    def test_error_state_answer_is_red(self):
        self.assertEqual(self.verdict(self.ERROR_STATE), "tool_call_error_state")

    def test_module_requires_all_three_conditions(self):
        text = module_text()
        # Условия живут в самом модуле, а не только в этой модели.
        self.assertIn("Server:\\s*healthy", text.replace("'", ""), "модуль не проверяет признак живого движка")
        self.assertIn("$rcall.json.error", text)
        self.assertIn("$rcall.json.result.isError -eq $true", text)
        self.assertIn("tool_call_error_state", text)
        self.assertIn("tool_call_unexpected_answer", text)
        # Прежний зелёный без доказательства снят: иначе откат правки пройдёт молча.
        self.assertNotIn("$n5 += 'tool_call_answered: opencode_status'\n", text)
        self.assertIn("tool_call_answered: opencode_status, Server: healthy", text)


if __name__ == "__main__":
    unittest.main()
