"""Static tests for the FOK installer modules and manifest invariants.

Ничего не устанавливается и сеть не трогается: проверяется текст модулей
(загрузка идёт по archive-полям, установленный бинарник сверяется парой
size_bytes + sha256) и форма манифеста версий.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULES = ROOT / "installer" / "fok" / "modules"
COMMON = ROOT / "installer" / "fok" / "common.psm1"
MANIFEST = ROOT / "releases" / "manifest.json"


def module_text(name: str) -> str:
    return (MODULES / name).read_text(encoding="utf-8-sig")


def manifest_entries() -> dict:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))["entries"]


class TestArchiveDownloadAlignment(unittest.TestCase):
    def test_python_downloads_archive_not_source_url(self):
        t = module_text("02-python.ps1")
        self.assertIn("Invoke-PerplDownload -Url $e.archive_url", t)
        self.assertIn("$e.archive_size_bytes", t)
        self.assertIn("$e.archive_sha256", t)
        self.assertNotIn("$e.source_url", t)

    def test_python_uses_archive_assert(self):
        self.assertIn("Assert-PerplArchiveEntry -Entry $e -Name 'python'", module_text("02-python.ps1"))

    def test_python_verifies_installed_binary(self):
        t = module_text("02-python.ps1")
        self.assertIn("Get-PerplFileHash -Path $pyExe", t)
        self.assertIn("$e.sha256.ToUpper()", t)
        self.assertIn("(Get-Item $pyExe).Length -ne $e.size_bytes", t)

    def test_node_downloads_archive_not_source_url(self):
        t = module_text("03-node.ps1")
        self.assertIn("Invoke-PerplDownload -Url $e.archive_url", t)
        self.assertIn("$e.archive_size_bytes", t)
        self.assertIn("$e.archive_sha256", t)
        self.assertNotIn("$e.source_url", t)

    def test_node_uses_archive_assert(self):
        self.assertIn("Assert-PerplArchiveEntry -Entry $e -Name 'node'", module_text("03-node.ps1"))

    def test_node_verifies_installed_binary(self):
        t = module_text("03-node.ps1")
        self.assertIn("Get-PerplFileHash -Path $nodeExe", t)
        self.assertIn("$e.sha256.ToUpper()", t)
        self.assertIn("(Get-Item $nodeExe).Length -ne $e.size_bytes", t)

    def test_ngrok_has_no_source_url_fallback(self):
        t = module_text("05-ngrok.ps1")
        self.assertNotIn("$e.source_url", t)
        self.assertIn("$e.archive_url", t)

    def test_ngrok_unpacks_archive_and_verifies_binary(self):
        t = module_text("05-ngrok.ps1")
        self.assertIn("Expand-Archive -Path $zip -DestinationPath $unpack -Force", t)
        self.assertIn("ngrok.exe из архива не совпал с манифестом", t)
        self.assertIn("$e.archive_sha256", t)

    def test_ngrok_signature_is_checked_after_binary_hash(self):
        # Живой факт 8r4: вторая проверка подписи на установленном 3.39.11 не
        # состоялась — канал к узлу на время установки снят, откат вернул прежний
        # файл раньше возврата канала. Решение по варианту А: проверка живёт в
        # модуле и переживает откат через журнал. Издатель — по субъекту
        # сертификата; отпечаток подписи ngrok снят живьём в 8r3 и 8r4.
        t = module_text("05-ngrok.ps1")
        self.assertIn("$sig = Get-AuthenticodeSignature -LiteralPath $ngrokPath", t)
        self.assertIn("$sig.Status -ne 'Valid' -or $sigSubject -notlike '*ngrok, Inc.*'", t)
        self.assertIn("подпись ngrok.exe не подтверждена", t)
        self.assertIn("Write-PerplJournal -Event info -Step 'ngrok' -Data @{ signature_status", t)
        self.assertIn("C1C9BFD40F4A6DBE7CA9023602390685E4CDCE4D", t)
        self.assertLess(t.index("$liveHash -ne $e.sha256.ToUpper()"), t.index("Get-AuthenticodeSignature"))
        self.assertLess(t.index("Get-AuthenticodeSignature"), t.index("Invoke-PerplProcess -FilePath $ngrokPath -Arguments 'version'"))

    def test_nssm_downloads_the_binary_itself_not_an_archive(self):
        # Находка аудита шага 22, Н1: в манифесте позиция nssm — бинарник
        # nssm.exe, а модуль скачивал его как zip и распаковывал архивом.
        t = module_text("04-nssm.ps1")
        self.assertIn("Invoke-PerplDownload -Url $e.source_url -OutFile $nssmPath", t)
        self.assertNotIn("Expand-Archive", t)
        self.assertNotIn("perpl-nssm.zip", t)

    def test_common_defines_and_exports_archive_assert(self):
        t = COMMON.read_text(encoding="utf-8-sig")
        self.assertIn("function Assert-PerplArchiveEntry {", t)
        self.assertIn("Assert-PerplManifestEntry, Assert-PerplArchiveEntry", t)

    def test_archive_assert_requires_all_four_fields(self):
        t = COMMON.read_text(encoding="utf-8-sig")
        block = t.split("function Assert-PerplArchiveEntry {", 1)[1].split("\n}", 1)[0]
        for field in ("version", "archive_url", "archive_size_bytes", "archive_sha256"):
            self.assertIn("'" + field + "'", block)

class TestManifestArchiveShape(unittest.TestCase):
    def test_archive_triplet_complete(self):
        for name, e in manifest_entries().items():
            if not e.get("archive_url"):
                continue
            self.assertIsInstance(e.get("archive_size_bytes"), int, name)
            self.assertGreater(e["archive_size_bytes"], 0, name)
            sha = e.get("archive_sha256") or ""
            self.assertRegex(sha, re.compile(r"^[0-9A-F]{64}$"), name)

    def test_binary_pair_consistent(self):
        for name, e in manifest_entries().items():
            has_size = e.get("size_bytes") is not None
            has_sha = e.get("sha256") is not None
            self.assertEqual(has_size, has_sha, name)
            if has_sha:
                self.assertRegex(e["sha256"], re.compile(r"^[0-9A-F]{64}$"), name)


class TestServiceEnvironmentHelper(unittest.TestCase):
    """Один помощник окружения службы на модули 06, 08 и 09 (решение 29.12.2026)."""

    def helper_block(self) -> str:
        t = COMMON.read_text(encoding="utf-8-sig")
        self.assertIn("function Set-PerplNssmEnvironment {", t)
        return t.split("function Set-PerplNssmEnvironment {", 1)[1].split("\n}\n", 1)[0]

    def test_helper_is_exported(self):
        t = COMMON.read_text(encoding="utf-8-sig")
        self.assertIn("Install-PerplNssmService, Set-PerplNssmEnvironment", t)

    def test_helper_reads_nssm_in_utf16(self):
        block = self.helper_block()
        # Без смены кодировки вывод nssm приходит разряженным и записи считаются неверно.
        self.assertIn("[Console]::OutputEncoding = [Text.Encoding]::Unicode", block)
        self.assertEqual(block.count("[Text.Encoding]::Unicode"), 2)

    def test_helper_writes_one_environment_record(self):
        block = self.helper_block()
        self.assertIn("'AppEnvironmentExtra'", block)
        self.assertEqual(block.count("'AppEnvironmentExtra'"), 1)

    def test_helper_merges_and_keeps_foreign_records(self):
        block = self.helper_block()
        self.assertIn("$Variables.ContainsKey($nm)", block)
        self.assertIn("read-back потерял запись", block)

    def test_helper_rejects_empty_and_multiline_values(self):
        block = self.helper_block()
        self.assertIn("пустой набор переменных", block)
        self.assertIn("содержит перевод строки", block)

    def test_helper_never_prints_values(self):
        block = self.helper_block()
        # Значения уходят только в командную строку nssm: ни журнала, ни печати.
        self.assertNotIn("Write-PerplJournal", block)
        self.assertNotIn("Write-Host", block)


class TestConfigServiceArgumentsAndEnvironment(unittest.TestCase):
    """Схема принимает arguments и environment; секреты в конфиг не попадают."""

    def schema(self) -> dict:
        return json.loads((ROOT / "config" / "schema.json").read_text(encoding="utf-8"))

    def example(self) -> dict:
        return json.loads((ROOT / "config" / "example.json").read_text(encoding="utf-8"))

    def test_schema_service_item_has_arguments_and_environment(self):
        props = self.schema()["properties"]["services"]["items"]["properties"]
        self.assertIn("arguments", props)
        self.assertIn("environment", props)
        self.assertEqual(props["arguments"]["type"], "string")
        self.assertEqual(props["environment"]["type"], "object")

    def test_example_keychain_carries_no_profile_paths(self):
        # Дефект D9: путь профиля служебной учётки — факт узла (ProfileList по SID), а
        # не значение конфигурации, и валидатор такие имена у Keychain запрещает.
        svc = {s["name"]: s for s in self.example()["services"]}
        env = svc["AgentSecretsKeychain"].get("environment") or {}
        for name in ("USERPROFILE", "HOME", "APPDATA", "LOCALAPPDATA"):
            self.assertNotIn(name, env, "пример конфигурации несёт " + name + ", который валидатор запрещает")

    def test_example_secret_environment_is_marker_only(self):
        svc = {s["name"]: s for s in self.example()["services"]}
        env = svc["AgentSecretsOpaque"]["environment"]
        self.assertEqual(len(env), 2)
        for name, value in env.items():
            self.assertEqual(value, "vault:" + name)

    def test_example_arguments_match_stack_lock_shapes(self):
        svc = {s["name"]: s for s in self.example()["services"]}
        self.assertEqual(svc["AgentSecretsApi"]["arguments"], "core.asgi:application --host 127.0.0.1 --port 8000")
        self.assertEqual(svc["AgentSecretsOpaque"]["arguments"], "-addr 127.0.0.1:8790")
        self.assertEqual(svc["AgentSecretsPostgres"]["arguments"].split()[0], "runservice")


class TestAgentSecretsModule(unittest.TestCase):
    """Инварианты модуля 06-agentsecrets.ps1 и связанных артефактов."""

    def module(self) -> str:
        return (ROOT / "installer" / "fok" / "modules" / "06-agentsecrets.ps1").read_text(encoding="utf-8")

    def test_module_is_pure_ascii(self):
        raw = (ROOT / "installer" / "fok" / "modules" / "06-agentsecrets.ps1").read_bytes()
        bad = [b for b in raw if b > 0x7F]
        self.assertEqual(bad, [], "пакетный код .ps1 обязан быть чистым ASCII")

    def test_pgsql_is_pinned_archive_with_size_and_hash(self):
        text = self.module()
        self.assertIn("Assert-PerplArchiveEntry -Entry $pgEntry -Name 'pgsql'", text)
        self.assertIn("$pgEntry.archive_size_bytes", text)
        self.assertIn("$pgEntry.archive_sha256", text)
        self.assertIn("-ExpectedSha256 ([string]$pgEntry.archive_sha256)", text)

    def test_binaries_come_from_package_inventory_with_fingerprint_check(self):
        text = self.module()
        self.assertIn("function Get-PerplVaultPackageInventory", text)
        self.assertIn("agentsecrets-svc", text)
        self.assertIn("files.json", text)
        self.assertIn("does not match the package inventory", text)
        self.assertIn("read-back of $name failed", text)

    def test_initdb_runs_as_service_account_and_refuses_foreign_data(self):
        text = self.module()
        self.assertIn("New-ScheduledTaskAction", text)
        self.assertIn("Register-ScheduledTask", text)
        self.assertIn("Unregister-ScheduledTask", text)
        self.assertIn("data directory is not empty but has no PG_VERSION", text)
        self.assertIn("Get-PerplAccountPassword -Name $pgAccount", text)

    def test_initdb_task_takes_bare_account_name(self):
        # Живой факт 8r4 01.01.2027: задание, зарегистрированное с формой
        # '.\' + учётка, падает 0x80070534, а голое имя доказано живьём в
        # 91-acceptance-82.ps1 (задание W82-11, FOK 31.12.2026).
        body = self.module().split("function Initialize-PerplPostgresData {", 1)[1].split("\nfunction ", 1)[0]
        self.assertIn("Register-ScheduledTask -TaskName $taskName -Action $action -User $Account -Password $Password", body)
        self.assertNotIn(r"('.\' + $Account)", body)
        self.assertIn("0x80070534", body)
        self.assertIn("91-acceptance-82.ps1", body)

    def test_initdb_task_gets_batch_logon_right_before_registration(self):
        # Без SeBatchLogonRight планировщик отказывает 0x80070569 до старта
        # задания, поэтому право выдаётся до регистрации и по SID учётки.
        body = self.module().split("function Initialize-PerplPostgresData {", 1)[1].split("\nfunction ", 1)[0]
        grant = body.index("Set-PerplBatchLogonRight -Sid")
        self.assertLess(grant, body.index("Register-ScheduledTask -TaskName $taskName"))
        self.assertIn("Get-LocalUser -Name $Account", body)
        self.assertIn("-Mode add", body)
        self.assertIn("0x80070569", body)

    def test_service_account_gets_file_rights_before_initdb(self):
        # initdb пишет каталог данных и журнал от служебной учётки, а не от
        # учётки установки: права выдаются явно, по образцу 91-acceptance-82.
        step = self.module().split("# 4) initdb", 1)[1]
        self.assertIn(r"""foreach ($p in @($root, (Join-Path $root 'state')))""", step)
        self.assertIn(r"""/grant "' + $pgAccount + ':(X)"'""", step)
        self.assertIn(r"""-Arguments ('"' + $dataDir + '" /grant "' + $pgAccount + ':(OI)(CI)M"')""", step)
        self.assertIn(r"""-Arguments ('"' + (Split-Path $logFile) + '" /grant "' + $pgAccount + ':M"')""", step)
        self.assertLess(step.index("icacls"), step.index("Initialize-PerplPostgresData -PgBin"))

    def test_empty_directory_cleanup_removes_trees_without_prompt(self):
        # Пустой каталог с пустыми подкаталогами проходит проверку «файлов
        # нет», а Remove-Item без -Recurse спрашивает подтверждение и падает
        # в неинтерактивном режиме (живой факт rollback#16).
        removals = [ln.strip() for ln in self.module().splitlines() if "Remove-Item -LiteralPath $d " in ln]
        self.assertEqual(len(removals), 2, "оба места уборки каталогов должны нести -Recurse")
        for line in removals:
            self.assertIn("-Recurse -Force", line)
            self.assertIn("Get-ChildItem -LiteralPath $d -Recurse -File", line)

    def test_data_directory_rollback_is_registered_before_initdb(self):
        # Отказ initdb оставляет полузаполненный каталог, поэтому откат
        # регистрируется до запуска initdb, а не после успеха.
        text = self.module()
        step = text.split("# 4) initdb", 1)[1]
        registration = "Register-PerplRollback -Undo { param($p) if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p -Recurse -Force } } -UndoArgs @($dataDir)"
        self.assertLess(step.index(registration), step.index("Initialize-PerplPostgresData -PgBin"))
        self.assertEqual(text.count("-UndoArgs @($dataDir)"), 1, "регистрация отката каталога данных должна быть одна")

    def test_vault_markers_are_not_set_by_module_06(self):
        text = self.module()
        self.assertIn("if ($value -like 'vault:*')", text)
        self.assertIn("$value.Substring(6)", text)
        # Метка уходит в отчёт только именем: значение подставит модуль 07.
        self.assertIn("$pending += ($p.Name + '<-' + $value.Substring(6))", text)

    def test_only_secret_free_services_are_started(self):
        text = self.module()
        self.assertIn("foreach ($n in @('AgentSecretsPostgres', 'AgentSecretsKeychain'))", text)
        # Api и Opaque ставит модуль 07: у 06 они только в отчёте о передаче.
        self.assertIn("$result.deferred_to_07 = @('AgentSecretsApi', 'AgentSecretsOpaque')", text)
        start_block = text.split("$started = @{}", 1)[1]
        self.assertNotIn("AgentSecretsApi", start_block.split("$result.started", 1)[0])

    def test_api_and_opaque_are_not_created_by_module_06(self):
        text = self.module()
        targets = text.split("$targets = @{", 1)[1].split("}", 1)[0]
        self.assertIn("AgentSecretsKeychain", targets)
        self.assertNotIn("AgentSecretsApi", targets)
        self.assertNotIn("AgentSecretsOpaque", targets)
        # Программа Api появляется только после сборки venv в модуле 07, а
        # исходники API по решению по находке Н4 несёт модуль 06. Поэтому
        # запрет стоит на пути к программе и к venv, а не к исходникам.
        code = "\n".join(ln for ln in text.splitlines() if not ln.lstrip().startswith("#"))
        self.assertNotIn("as-venv", code)
        self.assertNotIn("Scripts\\uvicorn.exe", code)
        env_block = text.split("$envRecords = @{}", 1)[1].split("$result.environment_records", 1)[0]
        self.assertNotIn("AgentSecretsApi", env_block)

    def test_api_sources_travel_from_the_package_into_releases(self):
        # Находка Н4: пакет несёт дерево as-server-src с описью files.json, а
        # модуль 07 требует releases\as-server-src\agentsecrets-server-main.
        # Копирование живёт в 06: он идёт раньше 07 и держит свой откат.
        text = self.module()
        self.assertIn("function Get-PerplApiSourceInventory {", text)
        self.assertIn("function Add-PerplApiSourceTree {", text)
        self.assertIn("Join-Path $PackageDir 'as-server-src\\files.json'", text)
        self.assertIn("Join-Path $root 'releases\\as-server-src'", text)
        self.assertIn("does not match the package inventory", text)
        self.assertIn("read-back of API source", text)
        body = text.split("function Add-PerplApiSourceTree {", 1)[1].split("\nfunction ", 1)[0]
        self.assertIn("Register-PerplRollback", body)

    def test_api_sources_are_copied_before_initdb(self):
        text = self.module()
        call = text.index("Add-PerplApiSourceTree -PackageDir $env:PERPL_INSTALLER_DIR")
        self.assertLess(call, text.index("# 4) initdb"))

    def test_module_07_api_source_path_is_produced_by_module_06(self):
        # Сверка через модули: путь, который требует 07, обязан лежать внутри
        # каталога, который создаёт 06. Иначе чистая установка падает на 07.
        seven = (ROOT / "installer" / "fok" / "modules" / "07-secrets.ps1").read_text(encoding="utf-8-sig")
        six = self.module()
        destination = "releases\\as-server-src"
        required = "releases\\as-server-src\\agentsecrets-server-main"
        self.assertIn(required, seven)
        self.assertIn(destination, six)
        self.assertTrue(required.startswith(destination + "\\"))

    def test_postgres_dependency_on_rpcss_is_set_and_read_back(self):
        text = self.module()
        self.assertIn("sc.exe config $svcName depend= RPCSS", text)
        self.assertIn("sc.exe qc $svcName", text)
        self.assertIn("does not show the RPCSS dependency", text)

    def test_service_definitions_come_from_config_with_arguments(self):
        text = self.module()
        self.assertIn("installer config has no service $n", text)
        self.assertIn("installer config has no arguments for service $n", text)
        self.assertIn("$svc[[string]$s.name] = $s", text)


class TestPrefectModule(unittest.TestCase):
    """Module 08: venv from the pinned requirements, cmd.exe services, live nssm values."""

    def text(self) -> str:
        return module_text("08-prefect.ps1")

    def test_module_is_pure_ascii(self):
        raw = (MODULES / "08-prefect.ps1").read_bytes()
        self.assertEqual([b for b in raw if b > 127], [])

    def test_pin_is_read_from_requirements_file_not_hardcoded(self):
        t = self.text()
        self.assertIn("Get-PerplPinnedVersion -RequirementsPath $requirements -Package 'prefect'", t)
        self.assertIn("$reqRel = [string]$cfg.prefect.requirements_path", t)
        self.assertIn("must pin $Package exactly once", t)

    def test_venv_is_built_locally_from_requirements(self):
        t = self.text()
        self.assertIn("-m venv", t)
        self.assertIn("pip install --no-input --disable-pip-version-check --requirement", t)
        self.assertIn("[string]$cfg.prefect.venv_dir", t)

    def test_cli_version_proves_the_pin(self):
        t = self.text()
        self.assertIn("-Arguments '--version'", t)
        self.assertIn("prefect version mismatch", t)

    def test_builder_ships_the_vault_wrapper_template(self):
        # Шаблон обёртки живёт в tools рядом со сборщиком и обязан ехать в
        # пакет: без него модуль 07 остановится на отсутствии шаблона.
        text = (ROOT / "tools" / "build-fok-package.ps1").read_text(encoding="utf-8")
        assert "'prefect-vault.cmd.template'" in text
        template = ROOT / "tools" / "prefect-vault.cmd.template"
        assert template.is_file(), "шаблон обёртки обязан лежать рядом со сборщиком"

    def test_missing_vault_wrapper_is_a_hard_stop(self):
        t = self.text()
        self.assertIn("prefect-vault\\.cmd", t)
        self.assertIn("module 07 creates this wrapper from the repository template", t)
        self.assertIn("its absence at this step is a wrong step order", t)
        self.assertNotIn("not decided yet", t)

    def test_services_run_cmd_exe_with_arguments_from_config(self):
        t = self.text()
        self.assertIn("$program = Join-Path $env:SystemRoot 'System32\\cmd.exe'", t)
        self.assertIn("-Arguments ([string]$svc[$n].arguments)", t)
        self.assertIn("if ([string]::IsNullOrWhiteSpace([string]$svc[$n].arguments)) { throw", t)

    def test_localsystem_needs_no_password_and_is_read_back(self):
        t = self.text()
        self.assertIn("$systemAccounts = @('LocalSystem', 'SYSTEM', 'NT AUTHORITY\\SYSTEM')", t)
        self.assertIn("@('ObjectName', 'LocalSystem')", t)
        self.assertIn("$rbObj -notmatch", t)
        branch_local = t.index("$systemAccounts -contains $Account")
        self.assertLess(branch_local, t.index("Get-PerplAccountPassword -Name $Account"))

    def test_readiness_is_measured_by_401_on_protected_endpoint(self):
        # Урок L38: /api/health публичен по устройству Prefect и ничего не
        # доказывает про авторизацию. Готовность измеряется защищённым
        # эндпоинтом: анонимный запрос обязан получить 401.
        t = self.text()
        self.assertIn("/api/flow_runs?limit=1", t)
        self.assertIn("$state = 'protected'", t)
        self.assertIn("$code -eq 401", t)
        self.assertIn("the auth requirement is off", t)
        self.assertIn("did not answer $probe with 401 within 60 seconds", t)
        self.assertNotIn("$health =", t)
        self.assertNotIn("$result.health", t)

    def test_required_vault_markers_are_resolved_here(self):
        # Службы создаются в этом же шаге, поэтому их маркеры разрешает 08:
        # обязательный маркер без значения останавливает шаг.
        t = self.text()
        self.assertIn("Read-PerplSecretValue -Name $m.secret", t)
        self.assertIn("has no value: secret", t)
        self.assertIn("Starting the service without it would break it silently.", t)
        self.assertIn("$value -like 'vault:*'", t)

    def test_optional_markers_are_reported_not_skipped(self):
        # Необязательный маркер без значения не стоп, но и не молчание:
        # имя идёт в журнал и в отчёт установки.
        t = self.text()
        self.assertIn("optional_markers", t)
        self.assertIn("$line.IndexOf('=vault:')", t)
        self.assertIn("ENV_NAME=vault:SECRET_NAME", t)
        self.assertIn("Get-PerplOptionalMarkerAbsentText", t)
        self.assertIn("$absentOptional += ($n + ':' + $m.name)", t)
        self.assertIn("$result.optional_markers_absent = $absentOptional", t)
        self.assertIn("$script:PerplOptionalMarkersAbsent = $absentOptional", t)
        common = COMMON.read_text(encoding="utf-8")
        self.assertIn("function Get-PerplOptionalMarkerAbsentText", common)
        self.assertIn("значение отсутствует, доставит владелец", common)

    def test_install_message_prints_absent_optional_markers(self):
        install = (ROOT / "installer" / "fok" / "install-fok.ps1").read_text(encoding="utf-8")
        self.assertIn("$script:PerplOptionalMarkersAbsent", install)
        self.assertIn("Значения, которые доставит владелец: ", install)

    def test_example_config_carries_prefect_command_lines(self):
        # Новые командные строки закреплены дословно: обёртки хранилища в пути
        # служб нет, программы названы напрямую, обе службы идут под perpl_svc
        # (решение архитектора 30.12.2026: pplx_svc держит хранилище и обслуживает только AgentSecrets).
        example = json.loads((ROOT / "config" / "example.json").read_text(encoding="utf-8"))
        services = {s["name"]: s for s in example["services"]}
        self.assertEqual(
            services["perpl-prefect"]["arguments"],
            r"/c C:\Perpl_onprem\bin\start-prefect-server.cmd",
        )
        self.assertEqual(
            services["perpl-worker"]["arguments"],
            r"/c C:\Perpl_onprem\releases\prefect-venv\Scripts\prefect.exe worker start --pool perpl-process",
        )
        self.assertEqual(services["perpl-prefect"]["account"], "perpl_svc")
        self.assertEqual(services["perpl-worker"]["account"], "perpl_svc")
        self.assertEqual(
            sorted(services["perpl-worker"]["environment"]),
            ["PREFECT_API_AUTH_STRING", "PREFECT_API_URL", "PREFECT_HOME", "PYTHONIOENCODING", "PYTHONUTF8"],
        )
        self.assertEqual(
            services["perpl-prefect"]["environment"],
            {"PREFECT_SERVER_API_AUTH_STRING": "vault:PREFECT_SERVER_API_AUTH_STRING"},
        )
        self.assertEqual(
            services["perpl-worker"]["optional_markers"],
            [
                "DEEPSEEK_API_KEY=vault:DEEPSEEK_API_KEY",
                "MCP_PROXY_AUTH_TOKEN=vault:MCP_PROXY_AUTH_TOKEN",
                "OPENCODE_SERVER_PASSWORD=vault:OPENCODE_SERVER_PASSWORD",
            ],
        )

    def test_no_prefect_service_depends_on_the_vault_wrapper(self):
        # Сторож класса: возврат обёртки в командную строку службы обязан стать красным.
        example = json.loads((ROOT / "config" / "example.json").read_text(encoding="utf-8"))
        services = {s["name"]: s for s in example["services"]}
        for name in ("perpl-prefect", "perpl-worker"):
            self.assertNotIn("prefect-vault.cmd", services[name]["arguments"], name)
            self.assertNotIn(
                "prefect-vault.cmd",
                " ".join(services[name].get("environment", {}).values()),
                name,
            )

    def test_schema_knows_prefect_environment_names(self):
        schema = json.loads((ROOT / "config" / "schema.json").read_text(encoding="utf-8"))
        env = schema["properties"]["services"]["items"]["properties"]["environment"]["properties"]
        for name in ("PREFECT_API_URL", "PREFECT_HOME", "PYTHONUTF8", "PYTHONIOENCODING"):
            self.assertIn(name, env)

    def test_schema_knows_prefect_auth_markers_and_optional_list(self):
        # Схема называет маркеры Prefect и поле необязательных маркеров явно:
        # без этого валидатор даёт предупреждения об неизвестных ключах.
        schema = json.loads((ROOT / "config" / "schema.json").read_text(encoding="utf-8"))
        items = schema["properties"]["services"]["items"]["properties"]
        env = items["environment"]["properties"]
        for name in ("PREFECT_SERVER_API_AUTH_STRING", "PREFECT_API_AUTH_STRING"):
            self.assertIn(name, env)
        self.assertEqual(items["optional_markers"]["type"], "array")
        self.assertEqual(items["optional_markers"]["items"]["type"], "string")


class TestManifestAndPackageFacts(unittest.TestCase):
    """Пины манифеста и опись бинарей хранилища в сборщике пакета."""

    def entry(self, name: str) -> dict:
        manifest = json.loads((ROOT / "releases" / "manifest.json").read_text(encoding="utf-8"))
        return manifest["entries"][name]

    def test_manifest_lock_matches_manifest_bytes(self):
        raw = (ROOT / "releases" / "manifest.json").read_bytes()
        lock = json.loads((ROOT / "releases" / "manifest.lock.json").read_text(encoding="utf-8"))
        self.assertEqual(lock["sha256"], hashlib.sha256(raw).hexdigest().upper())

    def test_pgsql_entry_is_pinned_by_architect_confirmed_fingerprint(self):
        e = self.entry("pgsql")
        self.assertEqual(e["version"], "17.2")
        self.assertEqual(e["version_status"], "locked")
        self.assertEqual(e["archive_url"], "https://get.enterprisedb.com/postgresql/postgresql-17.2-1-windows-x64-binaries.zip")
        self.assertEqual(e["archive_size_bytes"], 311277532)
        self.assertEqual(e["archive_sha256"], "115EB69FA92430F162BDDA2ECED073B60FED538715FB3A19CE0BB8C2D8738D01")

    def test_keychain_auth_entry_points_to_package_carrier(self):
        e = self.entry("keychain-auth")
        self.assertEqual(e["version"], "4.1.0")
        self.assertIsNone(e["source_url"])
        self.assertIn("agentsecrets-svc", e["note"])
        self.assertIn("files.json", e["note"])

    def test_builder_writes_vault_inventory_inside_package(self):
        text = (ROOT / "tools" / "build-fok-package.ps1").read_text(encoding="utf-8")
        self.assertIn("$invDir = Join-Path $staging 'agentsecrets-svc'", text)
        self.assertIn("(Join-Path $invDir 'files.json')", text)
        self.assertIn("files = @($vaultFiles)", text)

    def test_api_ports_are_checked_before_install(self):
        example = json.loads((ROOT / "config" / "example.json").read_text(encoding="utf-8"))
        self.assertIn(8000, example["ports_check"])
        self.assertIn(8790, example["ports_check"])

    def test_every_service_port_is_checked_by_preconditions(self):
        # Найдено при реализации И: мост переехал с 8099 на 8100, а список
        # проверяемых портов остался прежним, поэтому занятый 8100 дал бы отказ
        # на шаге моста вместо отказа до начала установки.
        example = json.loads((ROOT / "config" / "example.json").read_text(encoding="utf-8"))
        checked = set(int(p) for p in example["ports_check"])
        service_ports = set(int(s["port"]) for s in example["services"] if s.get("port"))
        self.assertEqual(service_ports - checked, set())

class TestNssmCanonicalPath(unittest.TestCase):
    """Один канонический путь NSSM во всех модулях: releases\nssm\nssm.exe."""

    def test_no_module_points_to_missing_tools_nssm(self):
        offenders = []
        for p in sorted(MODULES.glob("*.ps1")):
            text = p.read_text(encoding="utf-8-sig")
            if r"'tools\nssm.exe'" in text:
                offenders.append(p.name)
        self.assertEqual(offenders, [], r"модули ссылаются на tools\nssm.exe, которого нет в пакете")

    def test_service_modules_use_releases_nssm(self):
        for name in ("06-agentsecrets.ps1", "08-" + "prefect.ps1", "10-watchdogs.ps1", "11-tunnel.ps1"):
            text = module_text(name)
            self.assertIn("Get-PerplNssm -NssmPath", text)
            self.assertIn(r"releases\nssm\nssm.exe", text)


    def test_every_module_spells_nssm_exe_with_the_leading_n(self):
        # Находка аудита шага 22, Н2: в 07-secrets.ps1 стояло releases\nssm\ssm.exe,
        # Get-PerplNssm падал на несуществующем пути, и две службы не создавались.
        offenders = []
        for p in sorted(MODULES.glob("*.ps1")):
            text = p.read_text(encoding="utf-8-sig")
            if re.search(r"(?<!n)ssm\.exe", text):
                offenders.append(p.name)
        self.assertEqual(offenders, [], "в модулях есть ssm.exe без ведущей n")

    def test_secrets_module_uses_releases_nssm(self):
        self.assertIn(r"releases\nssm\nssm.exe", module_text("07-secrets.ps1"))


class TestEngineModule(unittest.TestCase):
    """Модуль 09-engine: движок по живой форме службы laptop_2 (раздел 4 п.3,10)."""

    def test_engine_is_a_step_named_engine(self):
        self.assertIn("Invoke-PerplStep -Name 'engine'", module_text("09-engine.ps1"))

    def test_engine_runs_the_live_wrapper(self):
        t = module_text("09-engine.ps1")
        self.assertIn(r"bin\start-opencode.cmd", t)
        self.assertIn("'/c ' + $wrapper", t)

    def test_engine_verifies_binary_against_manifest(self):
        t = module_text("09-engine.ps1")
        self.assertIn("$m.manifest.entries.opencode", t)
        self.assertIn("Assert-PerplManifestEntry -Entry $e -Name 'opencode'", t)
        self.assertIn(r"releases\opencode\opencode.exe", t)
        self.assertIn("engine binary is absent", t)

    def test_engine_starts_after_keychain(self):
        t = module_text("09-engine.ps1")
        self.assertIn("AgentSecretsKeychain is absent", t)
        self.assertIn("AgentSecretsKeychain is $($kc.Status)", t)
        self.assertLess(t.index("AgentSecretsKeychain is absent"), t.index("Install-PerplCmdService"))

    def test_engine_keeps_profile_quirk_of_live_stack(self):
        # Известная особенность раздела 4 п.10: служба от perpl_eng, а профиль
        # pplx_svc; значения сняты с laptop_2 живым nssm get 29.12.2026.
        t = module_text("09-engine.ps1")
        for name in ("USERPROFILE", "HOME", "APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME"):
            self.assertIn(name + " = ", t)
        # Путь профиля при этом разрешается по SID из ProfileList (дефект D9), а не
        # зашивается: переустановка даёт учётке новый SID и суффиксный каталог.
        self.assertIn("$profile = Get-PerplProfilePath -Account $vaultAccount", t)
        self.assertNotIn("$profile = 'C:\\Users\\pplx_svc'", t)
        self.assertIn("'\\.config'", t)

    def test_engine_wrapper_stamps_every_log_line(self):
        # Журнал движка не содержит времени, из-за этого разбор падений упирался
        # в отсутствие метки. NSSM 2.24 параметр AppTimestampLog не поддерживает
        # (проверено живым nssm get 30.12.2026), поэтому префикс ставит фильтр
        # tools\stamp-lines.js прямо в обёртке запуска.
        t = (ROOT / "bin" / "start-opencode-inner.cmd").read_bytes().decode("ascii")
        self.assertIn(r"2>&1 | ", t)
        self.assertIn(r"tools\stamp-lines.js", t)
        self.assertIn('>> "C:\\Perpl_onprem\\logs\\opencode.log"', t)

    def test_engine_inner_wrapper_is_pure_ascii(self):
        raw = (ROOT / "bin" / "start-opencode-inner.cmd").read_bytes()
        self.assertEqual(raw, raw.decode("ascii").encode("ascii"))

    def test_engine_readiness_is_a_living_answer(self):
        t = module_text("09-engine.ps1")
        self.assertIn("Wait-PerplHttpAnswer -Url $probe", t)
        self.assertIn("$result.readiness_status = $answer.code", t)


class TestBridgeModule(unittest.TestCase):
    """Модуль 09-bridge: мост, переносимая обёртка и живой ответ (раздел 4 п.10)."""

    def test_bridge_is_a_step_named_bridge(self):
        self.assertIn("Invoke-PerplStep -Name 'bridge'", module_text("09-bridge.ps1"))

    def test_bridge_runs_the_live_wrapper(self):
        t = module_text("09-bridge.ps1")
        self.assertIn(r"bin\start-mcp-bridge.cmd", t)
        self.assertIn("'/c ' + $wrapper", t)

    def test_bridge_sets_proxy_port_from_config(self):
        # Обёртка переносима: порт берётся из переменной, а не правкой файла.
        t = module_text("09-bridge.ps1")
        self.assertIn("$portVar = [string]$svc.proxy_port_env", t)
        self.assertIn("$vars[$portVar] = [string]$port", t)
        self.assertIn("set \"PERPL_MCP_PROXY_PORT=8100\"", (ROOT / "bin" / "start-mcp-bridge.cmd").read_text(encoding="utf-8-sig"))

    def test_bridge_requires_runtime_parts_by_full_path(self):
        t = module_text("09-bridge.ps1")
        self.assertIn(r"releases\mcp-proxy-venv\Scripts\mcp-proxy.exe", t)
        self.assertIn(r"releases\opencode-mcp\node_modules\opencode-mcp\dist\index.js", t)
        self.assertIn("bridge runtime part is absent", t)
        self.assertLess(t.index("bridge runtime part is absent"), t.index("Install-PerplCmdService"))

    def test_bridge_starts_after_engine(self):
        t = module_text("09-bridge.ps1")
        self.assertIn("perpl-engine is absent", t)
        self.assertLess(t.index("perpl-engine is absent"), t.index("Install-PerplCmdService"))

    def test_bridge_readiness_is_a_living_answer(self):
        t = module_text("09-bridge.ps1")
        self.assertIn("Wait-PerplHttpAnswer -Url $probe", t)
        self.assertIn("$result.readiness_status = $answer.code", t)

    def test_bridge_and_engine_share_one_liveness_helper(self):
        c = COMMON.read_text(encoding="utf-8-sig")
        self.assertIn("function Wait-PerplHttpAnswer", c)
        self.assertNotIn("function Wait-PerplHttpAnswer", module_text("09-engine.ps1"))
        self.assertNotIn("function Wait-PerplHttpAnswer", module_text("09-bridge.ps1"))


class TestHeartbeatIsADeployment(unittest.TestCase):
    """Решение 29.12.2026: сердцебиение — деплоймент планировщика, не служба NSSM."""

    def design(self) -> str:
        return (ROOT / "docs" / "perpl-etap8-ustanovshchik-fok.md").read_text(encoding="utf-8")

    def test_design_names_the_deployment_and_window_services(self):
        t = self.design()
        self.assertIn("деплоймент планировщика perpl-heartbeat", t)
        self.assertIn("служб в окне 8.2 десять", t)
        self.assertNotIn("perpl-heartbeat на FOK — служба NSSM", t)
        # Шапка документа должна совпадать с реестром: в 1.3.10 она осталась 1.3.9.
        registry = json.loads((ROOT / "docs" / "perpl-docs-registry.json").read_text(encoding="utf-8"))
        version = [d for d in registry["documents"] if d["id"] == "perpl-etap8-ustanovshchik-fok"][0]["version"]
        self.assertIn("Версия " + version + ".", t)

    def test_design_gives_the_reason_with_proof(self):
        t = self.design()
        self.assertIn("вторым писателем", t)
        self.assertIn("E1037988D96D0165", t)
        self.assertIn("842 байта", t)

    def test_checklist_md_line_is_closed_to_fact(self):
        t = (ROOT / "installer" / "fok" / "acceptance-8.2-checklist.md").read_text(encoding="utf-8")
        self.assertIn("perpl-heartbeat: закрыто решением", t)
        self.assertNotIn("добавить при написании модуля 08", t)

    def test_checklist_json_matches(self):
        d = json.loads((ROOT / "installer" / "fok" / "acceptance-8.2-checklist.json").read_text(encoding="utf-8"))
        services = [x["name"] for x in d["criteria"][0]["services"]]
        self.assertEqual(len(services), 10)
        self.assertNotIn("perpl-heartbeat", services)
        self.assertIn("perpl-ngrok-bridge", services)
        self.assertIn("perpl-limit", services)
        self.assertIn("десяти служб", d["criteria"][0]["what"])
        self.assertIn("девяти службам", d["criteria"][1]["what"])
        item = [u for u in d["deferred_updates"] if u["item"] == "perpl-heartbeat"][0]
        self.assertEqual(item["status"], "закрыто решением архитектора")
        self.assertIn("деплоймент perpl-heartbeat", item["action"])

    def test_uninstall_does_not_remove_a_heartbeat_service(self):
        t = (ROOT / "installer" / "fok" / "uninstall-fok.ps1").read_text(encoding="utf-8-sig")
        self.assertNotIn("perpl-heartbeat", t)

    def test_watchdog_comment_sends_heartbeat_to_the_catalog_step(self):
        t = module_text("10-watchdogs.ps1")
        self.assertIn("деплоймент планировщика", t)
        self.assertNotIn("регистрируется модулем 08", t)


class TestBridgeTunnelAndPublicEndpoint(unittest.TestCase):
    """Порция 2 шага 13: служба туннеля моста, политика из шаблона, писатель артефакта."""

    def test_policy_template_carries_no_secret_and_a_marker(self):
        t = (ROOT / "tools" / "ngrok-bridge-policy.yml.template").read_text(encoding="utf-8")
        self.assertIn("{{BRIDGE_TOKEN}}", t)
        self.assertIn("status_code: 401", t)
        self.assertIn("host: 127.0.0.1:8099", t)
        self.assertIn("hasReqHeader('Authorization')", t)
        # Шаблон едет в пакете, поэтому в нём не может быть значения токена.
        self.assertNotIn("Bearer ey", t)

    def test_policy_template_is_pure_ascii(self):
        raw = (ROOT / "tools" / "ngrok-bridge-policy.yml.template").read_bytes()
        self.assertEqual(raw, raw.decode("ascii").encode("ascii"))

    def test_bridge_wrapper_is_ascii_and_takes_token_from_process_env(self):
        # Слово архитектора 30.12.2026: токен приходит окружением службы, а
        # машинное чтение остаётся запасным путём для узлов, поставленных до
        # этой правки (laptop_2).
        raw = (ROOT / "tools" / "start-ngrok-bridge-fok.ps1").read_bytes()
        t = raw.decode("ascii")
        self.assertIn("[Environment]::GetEnvironmentVariable('NGROK_AUTHTOKEN', 'Process')", t)
        self.assertIn("[Environment]::GetEnvironmentVariable('NGROK_AUTHTOKEN', 'Machine')", t)
        self.assertLess(
            t.index("'NGROK_AUTHTOKEN', 'Process'"),
            t.index("'NGROK_AUTHTOKEN', 'Machine'"),
            "окружение процесса читается первым, машинное только как запасное",
        )
        self.assertIn("--traffic-policy-file", t)
        self.assertIn("NGROK_BRIDGE_POLICY_ABSENT", t)
        self.assertIn("PERPL_MCP_PROXY_PORT", t)
        self.assertNotIn("--config", t)

    def test_package_ships_the_bridge_tools(self):
        t = (ROOT / "tools" / "build-fok-package.ps1").read_text(encoding="utf-8-sig")
        self.assertIn("start-ngrok-bridge-fok.ps1", t)
        self.assertIn("ngrok-bridge-policy.yml.template", t)

    def test_tunnel_module_renders_policy_from_vault_token(self):
        t = module_text("11-tunnel.ps1")
        self.assertIn("Read-PerplSecretValue -Name $tokenName", t)
        self.assertIn("$templateText.Replace('{{BRIDGE_TOKEN}}', $tokenValue)", t)
        self.assertIn("$templateText -notmatch '\\{\\{BRIDGE_TOKEN\\}\\}'", t)
        self.assertIn("token_length = $tokenValue.Length", t)
        # Значение токена не уходит ни в вывод шага, ни в журнал: только в файл политики.
        self.assertNotIn("Write-Output $tokenValue", t)
        self.assertNotIn("$tokenValue |", t)

    def test_policy_file_acl_limits_readers(self):
        t = module_text("11-tunnel.ps1")
        self.assertIn("/inheritance:r", t)
        self.assertIn("'*S-1-5-18:(F)'", t)
        self.assertIn("'*S-1-5-32-544:(F)'", t)
        self.assertIn("($acct + ':(R)')", t)

    def test_bridge_tunnel_is_a_second_service_with_its_own_wrapper(self):
        t = module_text("11-tunnel.ps1")
        self.assertIn("-ServiceName 'perpl-ngrok-bridge'", t)
        self.assertIn(r"tools\start-ngrok-bridge-fok.ps1", t)
        self.assertIn("PERPL_MCP_PROXY_PORT = [string]$entryPort", t)
        self.assertIn("$entryPort = [int]$entrySvc.port", t)

    def test_tunnel_module_writes_the_public_endpoint_artifact(self):
        t = module_text("11-tunnel.ps1")
        self.assertIn(r"state\ops\fok-public-endpoint.txt", t)
        self.assertIn("'address=' + $publicUrl", t)
        self.assertIn("'port=' + $entryPort", t)
        self.assertIn("Register-PerplRollback", t)

    def test_uninstall_removes_the_bridge_tunnel_service(self):
        t = (ROOT / "installer" / "fok" / "uninstall-fok.ps1").read_text(encoding="utf-8-sig")
        self.assertIn("'perpl-ngrok-bridge'", t)

    def test_public_endpoint_log_is_the_primary_path(self):
        # Проба архитектора 29.12.2026 (ngrok 3.39.17): второй агент смещается
        # на 4041, поэтому API 4040 не может быть основным путём.
        t = module_text("11-tunnel.ps1")
        self.assertIn("logs\\ngrok-bridge.log", t)
        self.assertLess(t.index("Select-String -LiteralPath $logPath"), t.index("for ($apiPort = 4040"))
        self.assertIn("$publicSource = 'log'", t)

    def test_public_endpoint_api_fallback_scans_ports(self):
        t = module_text("11-tunnel.ps1")
        self.assertIn("for ($apiPort = 4040; $apiPort -le 4044; $apiPort++)", t)
        self.assertIn("'/api/tunnels'", t)
        self.assertIn("$publicSource = 'api'", t)
        self.assertIn("ни лог службы, ни локальный API ngrok", t)

    def test_design_records_web_port_auto_shift(self):
        t = (ROOT / "docs" / "perpl-etap8-ustanovshchik-fok.md").read_text(encoding="utf-8")
        self.assertIn("starting web service addr=127.0.0.1:4041", t)
        self.assertIn("ngrok 3.39.17", t)
        self.assertIn("основным путём из logfmt-лога", t)

    def test_bridge_module_does_not_write_the_public_endpoint(self):
        t = module_text("09-bridge.ps1")
        self.assertNotIn("fok-public-endpoint.txt", t)

    def test_lock_keeps_the_bridge_tunnel_as_installer_target(self):
        d = json.loads((ROOT / "installer" / "fok" / "stack-services-lock.json").read_text(encoding="utf-8-sig"))
        entry = [x for x in d["services"] if x["name"] == "perpl-ngrok-bridge"][0]
        self.assertFalse(entry["present"])
        self.assertIn("installer target", entry["note"])


class TestPackageCarriers(unittest.TestCase):
    """Пакет обязан нести requirements и дерево исходников API хранилища."""

    def builder(self) -> str:
        return (ROOT / "tools" / "build-fok-package.ps1").read_text(encoding="utf-8-sig")

    def test_builder_ships_requirements_for_prefect(self):
        t = self.builder()
        self.assertIn("$reqDir = Join-Path $RepoRoot 'requirements'", t)
        self.assertIn(r'dst = "requirements\$rel"', t)
        self.assertIn("нет каталога закреплённых зависимостей: requirements", t)

    def test_builder_ships_api_sources_with_inventory(self):
        t = self.builder()
        self.assertIn("[string]$AsServerSrc", t)
        self.assertIn("$asInvDir = Join-Path $staging 'as-server-src'", t)
        self.assertIn("files = @($asInventory)", t)
        self.assertIn("нет каталога исходников API хранилища", t)
        self.assertIn("as_server_src_files = @($asInventory)", t)

    def test_builder_excludes_env_files_from_api_sources(self):
        t = self.builder()
        self.assertIn(r"'^\.env($|\.)'", t)
        self.assertIn(".env.example", t)

    def test_builder_excludes_service_logs_from_api_sources(self):
        # Живой журнал службы — изменяемый файл узла, а не исходник: django
        # держит logs\django.log с режимом совместного доступа, который
        # Get-FileHash не проходит (прогон 29.12.2026 встал на этом файле).
        # Каталог logs исключается тем же механизмом, что venv и __pycache__,
        # и исключение видно в протоколе сборки и в bundle.lock.json.
        t = self.builder()
        self.assertIn(r"(__pycache__|\.venv|venv|node_modules|\.git|logs)", t)
        self.assertIn("$asSkipped += $rel", t)
        self.assertIn("as_server_src_skipped = @($asSkipped)", t)

    def test_runtime_tools_named_by_wrappers_are_shipped(self):
        # Находка Н7: обёртки bin зовут tools\stamp-lines.js и
        # tools\prefect-schedules.py, а сборщик их не перечислял. Тест берёт
        # имена из самих обёрток, поэтому новая обёртка не проскочит молча.
        t = self.builder()
        names = set()
        for cmd in (ROOT / "bin").glob("*.cmd"):
            for m in re.finditer(r"tools[\\/]([A-Za-z0-9_.\-]+\.(?:js|py|ps1))", cmd.read_text(encoding="utf-8", errors="replace")):
                names.add(m.group(1))
        self.assertIn("stamp-lines.js", names)
        self.assertIn("prefect-schedules.py", names)
        for name in sorted(names):
            self.assertIn("'" + name + "'", t, "сборщик не несёт инструмент " + name)

    def test_builder_takes_opaque_sidecar_from_live_stack_bin(self):
        # Решение архитектора 29.12.2026: opaque-sidecar.exe входит в пакет из
        # bin живого стека, путь задаётся параметром, а ожидаемые размер и
        # отпечаток берутся из замка служб стека.
        t = self.builder()
        self.assertIn("[string]$OpaqueSidecar = 'C:\\Perpl_onprem\\bin\\opaque-sidecar.exe'", t)
        self.assertIn("[string]$ServicesLock = ''", t)
        self.assertIn(r"'installer\fok\stack-services-lock.json'", t)
        self.assertIn("$lockDoc = Get-Content -LiteralPath $lockPath -Raw | ConvertFrom-Json", t)

    def test_builder_stops_when_opaque_sidecar_source_is_absent(self):
        # Отсутствие источника — ошибка сборки, а не предупреждение, и она
        # срабатывает до чтения размера и до записи в опись.
        t = self.builder()
        missing = 'throw "нет бинарника $opaqueName'
        self.assertIn(missing, t)
        self.assertLess(t.index("if (-not (Test-Path -LiteralPath $OpaqueSidecar))"), t.index("$opaqueSize = (Get-Item"))
        self.assertLess(t.index(missing), t.index("$vaultFiles += @{ name = $opaqueName"))

    def test_builder_stops_on_opaque_sidecar_fingerprint_mismatch(self):
        # Расхождение размера или отпечатка останавливает сборку до копирования.
        t = self.builder()
        self.assertIn("if ($opaqueSize -ne $wantSize -or $opaqueHash -ne $wantHash)", t)
        self.assertIn("Сборка остановлена до копирования", t)
        self.assertLess(t.index("if ($opaqueSize -ne $wantSize"), t.index("$vaultFiles += @{ name = $opaqueName"))

    def test_builder_puts_verified_opaque_sidecar_into_vault_inventory(self):
        # Совпадение с замком: файл едет в agentsecrets-svc и попадает в опись
        # пакета тем же механизмом, что и бинарники хранилища.
        t = self.builder()
        self.assertIn("$vaultFiles += @{ name = $opaqueName; size = $opaqueSize; sha256 = $opaqueHash; origin = $OpaqueSidecar }", t)
        self.assertIn('("agentsecrets-svc\\" + $opaqueName)', t)
        self.assertIn("opaque_sidecar_status = $opaqueStatus", t)


class TestRequirementsReachTheInstallRoot(unittest.TestCase):
    """Находка Н3: пакет несёт requirements, а в корень установки их никто не копировал."""

    def catalog(self) -> str:
        return (ROOT / "installer" / "fok" / "modules" / "12-catalog.ps1").read_text(encoding="utf-8-sig")

    def test_catalog_copies_requirements_into_the_root(self):
        t = self.catalog()
        self.assertIn("foreach ($part in @('bin', 'tools', 'requirements'))", t)
        self.assertIn("Join-Path $script:Root $part", t)

    def test_uninstall_removes_requirements(self):
        t = UNINSTALL.read_text(encoding="utf-8-sig")
        self.assertIn("'catalog', 'bin', 'tools', 'requirements',", t)

    def test_every_pinned_input_under_requirements_is_covered_by_the_copy(self):
        # Закреплённые входы модулей 08 и 09 живут в requirements манифеста, а
        # код ищет их от корня установки: копия каталога обязана быть.
        manifest = json.loads((ROOT / "releases" / "manifest.json").read_text(encoding="utf-8-sig"))
        paths = [e["inputs_path"] for e in manifest["entries"].values() if e.get("inputs_path")]
        self.assertTrue(paths, "в манифесте нет ни одного inputs_path, сверять нечего")
        for p in paths:
            self.assertTrue(p.startswith("requirements\\"), p)
        self.assertIn("'requirements'", self.catalog())


class TestConfigTreeReachesTheInstallRoot(unittest.TestCase):
    """Блокер окна 30.12.2026: 09-limit берёт из корня config\\limit-params.example.json,
    а 12-catalog переносил только catalog, bin, tools, requirements и prefect.yaml."""

    def catalog(self) -> str:
        return (ROOT / "installer" / "fok" / "modules" / "12-catalog.ps1").read_text(encoding="utf-8-sig")

    def test_catalog_copies_config_into_the_root(self):
        t = self.catalog()
        self.assertIn("$cfgSrc = Join-Path $pkgDir 'config'", t)
        self.assertIn("Copy-PerplTree -Src $cfgSrc -Dst (Join-Path $script:Root 'config')", t)
        # копия идёт тем же механизмом, что и деревья: файлы попадают в списки
        # копии и каталогов, по которым шаг регистрирует откат
        # Конфликты config идут своим списком: по общему их не отличить от
        # конфликтов деревьев, а причина у них другая (Б8 аудита 01.01.2027).
        line = "Copy-PerplTree -Src $cfgSrc -Dst (Join-Path $script:Root 'config') -CopiedList ([ref]$copied) -Conflicts ([ref]$cfgConflicts) -DirsList ([ref]$madeDirs)"
        self.assertIn(line, t)

    def test_missing_config_in_package_stops_the_step(self):
        t = self.catalog()
        self.assertIn('if (-not (Test-Path $cfgSrc)) { throw "каталог config в пакете не найден: $cfgSrc" }', t)

    def test_builder_ships_the_limit_params_example(self):
        t = (ROOT / "tools" / "build-fok-package.ps1").read_text(encoding="utf-8-sig")
        self.assertIn("config\\limit-params.example.json", t)


class TestConfigOwnershipConflictDoesNotStopTheStep(unittest.TestCase):
    """Пункт 8 P4E 30.12.2026: config\\opencode.jsonc переживает снятие установки,
    12-catalog бросал общий конфликт каталога, и чужой файл останавливал шаг 12
    раньше, чем вступали правила 09-engine. Отличие названо прямо, шаг не падает."""

    def catalog(self) -> str:
        return (ROOT / "installer" / "fok" / "modules" / "12-catalog.ps1").read_text(encoding="utf-8-sig")

    def test_differing_config_is_named_and_left_untouched(self):
        t = self.catalog()
        self.assertIn("$cfgOwnState = 'existing_untouched'", t)
        self.assertIn(
            "Write-Host 'config\\opencode.jsonc существует и отличается от шаблона пакета — существующий не тронут; "
            "движок читает C:\\ProgramData\\opencode\\opencode.jsonc (шаг 09-engine)'",
            t,
        )
        self.assertIn("return @{ copied = $copied.Count;", t)
        self.assertIn("config_own = $cfgOwnState", t)

    def test_config_is_taken_out_of_conflicts_before_the_general_throw(self):
        t = self.catalog()
        cut = "$conflicts = @($conflicts | Where-Object { $_ -notmatch '(^|\\\\)opencode\\.jsonc$' })"
        throw = 'throw "конфликт каталога: отличаются'
        self.assertIn(cut, t)
        self.assertIn(throw, t)
        # исключение обязано стоять до общего отказа шага, иначе чужой файл
        # по-прежнему валит 12-catalog
        self.assertLess(t.index(cut), t.index(throw))
        # одинаковый с шаблоном файл отличием не считается
        self.assertIn("if ((Test-Path -LiteralPath $cfgOwnSrc) -and ((Get-PerplFileHash -Path $cfgOwnSrc) -eq (Get-PerplFileHash -Path $cfgOwnDst)))", t)


class TestConfigCatalogOnReinstall(unittest.TestCase):
    """Б8 аудита P4E 01.01.2027: снятие установки намеренно оставляет каталог config
    (config\\ngrok-policy.yml хранит значение токена моста), а 12-catalog при
    повторной установке видит отличающийся файл и валит шаг общим конфликтом
    каталога. Для окна с одним пакетом это не стреляет, но пакет с изменённым
    config после снятия не ставится, и причина отказа не названа.

    Решение: конфликты config собираются отдельным списком и отказ по ним
    называет файлы, причину (каталог переживает снятие намеренно) и что делать.
    Молчаливой замены нет: значение токена на узле не затирается.
    """

    def catalog(self) -> str:
        return (ROOT / "installer" / "fok" / "modules" / "12-catalog.ps1").read_text(encoding="utf-8-sig")

    def test_config_conflicts_are_collected_separately(self):
        t = self.catalog()
        self.assertIn("$cfgConflicts = @()", t)
        line = "Copy-PerplTree -Src $cfgSrc -Dst (Join-Path $script:Root 'config') -CopiedList ([ref]$copied) -Conflicts ([ref]$cfgConflicts) -DirsList ([ref]$madeDirs)"
        self.assertIn(line, t, "конфликты config обязаны идти своим списком, иначе их не отличить от конфликтов деревьев")

    def test_the_refusal_names_the_config_leftover_and_its_reason(self):
        t = self.catalog()
        self.assertIn("if ($cfgConflicts.Count -gt 0) {", t, "нет отдельного отказа по каталогу config")
        self.assertIn("каталог config на узле отличается от пакета", t)
        self.assertIn("переживает снятие установки намеренно", t)
        # Отказ обязан стоять после регистрации откатa скопированного: иначе шаг
        # оставит смешанное состояние (часть файлов скопирована, откат не записан).
        self.assertLess(
            t.index("Register-PerplRollback -Undo {"),
            t.index("if ($cfgConflicts.Count -gt 0) {"),
            "отказ по config стоит раньше регистрации откатa скопированного",
        )

    def test_other_trees_still_stop_the_step_with_the_generic_conflict(self):
        t = self.catalog()
        self.assertIn('throw "конфликт каталога: отличаются', t)


    def test_live_step_names_the_config_leftover_and_keeps_it(self):
        # Живая проба на подставном пакете и подставном корне: отличающийся
        # config\ngrok-policy.yml остаётся нетронутым, отказ называет файл и
        # причину, откат скопированного зарегистрирован до отказа.
        import subprocess
        import tempfile

        pwsh = _pwsh()
        if not pwsh:
            self.skipTest("pwsh не найден")
        with tempfile.TemporaryDirectory() as td:
            pkg = Path(td) / "pkg"
            root = Path(td) / "root"
            (pkg / "catalog").mkdir(parents=True)
            (pkg / "config").mkdir()
            (pkg / "config" / "ngrok-policy.yml").write_text("new-policy\n", encoding="utf-8")
            (pkg / "config" / "limit-params.example.json").write_text("{}\n", encoding="utf-8")
            (pkg / "catalog" / "task.ps1").write_text("task\n", encoding="utf-8")
            (pkg / "prefect.yaml").write_text("[]\n", encoding="utf-8")
            (root / "config").mkdir(parents=True)
            (root / "config" / "ngrok-policy.yml").write_text("old-policy\n", encoding="utf-8")
            source = (ROOT / "installer" / "fok" / "modules" / "12-catalog.ps1").read_text(encoding="utf-8-sig")
            slice_ = source[source.index("function Copy-PerplTree {"):]
            script = (
                "$ErrorActionPreference = 'Stop'\n"
                "function global:Get-PerplFileHash { param($Path) (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash }\n"
                "function global:Register-PerplRollback { param($Undo, $UndoArgs) 'ROLLBACK=registered' | Write-Output }\n"
                "function global:Invoke-PerplStep { param($Name, $Body) & $Body }\n"
                "$script:Root = " + _ps_literal(str(root)) + "\n"
                "$env:PERPL_INSTALLER_DIR = " + _ps_literal(str(pkg)) + "\n"
                "try {\n" + slice_ + "\n} catch { 'THROW=' + $_.Exception.Message }\n"
                "'POLICY=' + (Get-Content -LiteralPath " + _ps_literal(str(root / "config" / "ngrok-policy.yml")) + " -Raw).Trim()\n"
            )
            path = Path(td) / "run.ps1"
            path.write_text(script, encoding="utf-8")
            out = subprocess.run([pwsh, "-NoProfile", "-NonInteractive", "-File", str(path)],
                                 capture_output=True, text=True, timeout=180)
        text = out.stdout or ""
        self.assertIn("ROLLBACK=registered", text, "откат скопированного не зарегистрирован: " + text[-600:])
        self.assertIn("POLICY=old-policy", text, "существующий config\\ngrok-policy.yml затёрт: " + text[-600:])
        throw = [l for l in text.splitlines() if l.startswith("THROW=")]
        self.assertEqual(len(throw), 1, "шаг не отказал на отличающемся config: " + text[-600:])
        self.assertIn("config\\ngrok-policy.yml", throw[0], "отказ не называет отличающийся файл: " + throw[0])
        self.assertIn("переживает снятие установки намеренно", throw[0])



class TestCopyPerplTreeCopiesEveryFile(unittest.TestCase):
    """Находка при живой пробе Б8: Copy-PerplTree объявляет параметр $Dst, а внутри
    пишет $dst — в PowerShell это ОДНА переменная (имена регистронезависимы), и
    после первого файла «корень назначения» становится путём этого файла. Второй
    файл дерева копируется в «файл/имя» и падает с «Could not find a part of the
    path», то есть шаг 12 не переносит ни один каталог с двумя и более файлами.
    """

    def test_live_tree_with_several_files_is_copied_whole(self):
        import subprocess
        import tempfile

        pwsh = _pwsh()
        if not pwsh:
            self.skipTest("pwsh не найден")
        source = (ROOT / "installer" / "fok" / "modules" / "12-catalog.ps1").read_text(encoding="utf-8-sig")
        slice_ = source[source.index("function Copy-PerplTree {"):source.index("Invoke-PerplStep -Name 'catalog'")]
        self.assertIn("function Copy-PerplTree {", slice_)
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "src"
            dst = Path(td) / "dst"
            (src / "nested").mkdir(parents=True)
            (src / "a.txt").write_text("a\n", encoding="utf-8")
            (src / "b.txt").write_text("b\n", encoding="utf-8")
            (src / "nested" / "c.txt").write_text("c\n", encoding="utf-8")
            script = (
                "$ErrorActionPreference = 'Stop'\n"
                "function global:Get-PerplFileHash { param($Path) (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash }\n"
                + slice_ +
                "\n$copied = @(); $conflicts = @(); $dirs = @()\n"
                "Copy-PerplTree -Src " + _ps_literal(str(src)) + " -Dst " + _ps_literal(str(dst)) +
                " -CopiedList ([ref]$copied) -Conflicts ([ref]$conflicts) -DirsList ([ref]$dirs)\n"
                "'COPIED=' + @($copied).Count\n"
                "'CONFLICTS=' + @($conflicts).Count\n"
                "'TREE=' + ((Get-ChildItem -LiteralPath " + _ps_literal(str(dst)) + " -Recurse -File | ForEach-Object { $_.FullName.Substring(" + str(len(str(dst))) + " + 1) } | Sort-Object) -join ',')\n"
            )
            path = Path(td) / "run.ps1"
            path.write_text(script, encoding="utf-8")
            out = subprocess.run([pwsh, "-NoProfile", "-NonInteractive", "-File", str(path)],
                                 capture_output=True, text=True, timeout=180)
        text = (out.stdout or "") + (out.stderr or "")
        self.assertIn("COPIED=3", text, "дерево скопировано не целиком: " + text[-500:])
        self.assertIn("CONFLICTS=0", text, "появились ложные конфликты: " + text[-500:])
        self.assertIn("TREE=a.txt,b.txt,nested/c.txt", text, "состав дерева на узле не тот: " + text[-500:])



class TestWatchdogRestartRights(unittest.TestCase):
    """Находка аудита 30.12.2026, пункт А: сторож перезапускает службы от perpl_svc,
    а прав на управление службой у этой учётки не было — Restart-Service вернул бы
    отказ 5, и первый рестарт по кулдауну пропал бы молча."""

    def read(self, rel: str) -> str:
        return (ROOT / rel).read_text(encoding="utf-8-sig")

    def test_helper_takes_sddl_before_the_change_and_registers_rollback(self):
        t = self.read("installer/fok/common.psm1")
        self.assertIn("function Grant-PerplServiceControl", t)
        self.assertIn("$before = (& sc.exe sdshow $ServiceName) -join ''", t)
        self.assertIn("Register-PerplRollback -Undo { param($p) & sc.exe sdset $p.name $p.sddl | Out-Null } -UndoArgs @(@{ name = $ServiceName; sddl = $before })", t)
        self.assertIn("$ace = '(A;;RPWPCR;;;' + $sid + ')'", t)

    def test_helper_reads_the_rights_back(self):
        t = self.read("installer/fok/common.psm1")
        self.assertIn("$back = (& sc.exe sdshow $ServiceName) -join ''", t)
        self.assertIn("if (-not $back.Contains($ace)) { throw", t)

    def test_every_watched_service_gets_the_right(self):
        # Restart-Service -Force останавливает и зависимые службы: perpl-engine
        # держит perpl-bridge, через него perpl-prefect, perpl-worker и
        # perpl-limit. Права нужны каждой (блокер 3, 30.12.2026). Службы моста
        # здесь нет: её настоящее имя perpl-ngrok-bridge, создаётся она в модуле
        # 11, и право ей выдаётся там же (блокер аудита 01.01.2027).
        t = self.read("installer/fok/modules/10-watchdogs.ps1")
        head = "foreach ($wdSvc in @("
        self.assertIn(head, t)
        body = t.split(head, 1)[1].split(")) {", 1)[0]
        names = [s.strip().strip("'") for s in body.split(",")]
        self.assertEqual(
            names,
            ["perpl-engine", "perpl-bridge", "perpl-prefect", "perpl-worker", "perpl-limit"],
        )
        for name in names:
            self.assertIn("'" + name + "'", body)
        self.assertIn("Grant-PerplServiceControl -ServiceName $wdSvc -Account 'perpl_svc'", t)
        self.assertIn("restart_rights = ($wdGranted -join ',')", t)

    def test_every_watched_name_is_a_service_name_of_the_stack(self):
        # Имя в списке прав — имя службы стека, а у всех служб стека префикс
        # perpl-. 'ngrok-bridge' было меткой профиля (13-profile.ps1), а не
        # службой: sc sdshow на такое имя отвечает 1060 «служба не установлена»,
        # то есть право не выдавалось никому, а шаг падал (блокер аудита
        # 01.01.2027). Проверка машинная: список читается из модуля.
        t = self.read("installer/fok/modules/10-watchdogs.ps1")
        body = t.split("foreach ($wdSvc in @(", 1)[1].split(")) {", 1)[0]
        names = [s.strip().strip("'") for s in body.split(",")]
        self.assertTrue(names, "список служб сторожа пуст")
        bad = [n for n in names if not n.startswith("perpl-")]
        self.assertEqual(bad, [], "в списке прав не имена служб стека: " + ", ".join(bad))

    def test_tunnel_service_gets_the_right_where_it_is_created(self):
        t = self.read("installer/fok/modules/11-tunnel.ps1")
        self.assertIn("$tunnelCtrl = Grant-PerplServiceControl -ServiceName 'perpl-ngrok-fok' -Account 'perpl_svc'", t)
        self.assertIn("watchdog_restart_right = $tunnelCtrl", t)

    def test_bridge_service_gets_the_right_where_it_is_created(self):
        # Службу моста создаёт модуль 11 и только он: значит и право сторожу на
        # её перезапуск выдаётся там же, после создания и запуска — ровно как у
        # туннеля perpl-ngrok-fok (блокер аудита 01.01.2027).
        t = self.read("installer/fok/modules/11-tunnel.ps1")
        create = t.index("-ServiceName 'perpl-ngrok-bridge'")
        start = t.index("Start-PerplService -Name 'perpl-ngrok-bridge'")
        grant = t.index("Grant-PerplServiceControl -ServiceName 'perpl-ngrok-bridge'")
        self.assertLess(create, grant, "право мосту выдаётся раньше создания службы")
        self.assertLess(start, grant, "право мосту выдаётся раньше запуска службы")
        self.assertIn(
            "$bridgeCtrl = Grant-PerplServiceControl -ServiceName 'perpl-ngrok-bridge' -Account 'perpl_svc'",
            t,
        )
        self.assertIn("bridge_watchdog_restart_right = $bridgeCtrl", t)

    def test_watchdog_checks_the_bridge_on_its_own_port(self):
        # Мост держит 8100, 8099 занят ограничителем: проба моста на 8099 мерила
        # чужую службу и перезапускала здоровый мост.
        t = self.read("tools/watchdog-fok.ps1")
        self.assertIn("'http://127.0.0.1:8100/mcp'", t)
        self.assertNotIn("'http://127.0.0.1:8099/mcp'", t)


class TestLimiterWatchdogNssmPath(unittest.TestCase):
    """Находка аудита 30.12.2026, пункт Б: сторож ограничителя искал nssm в tools,
    а установщик кладёт его в releases\nssm."""

    def test_nssm_path_points_at_the_release_directory(self):
        t = (ROOT / "catalog" / "perpl-limiter-watchdog" / "flow.py").read_text(encoding="utf-8-sig")
        self.assertIn('NSSM = ROOT + "/releases/nssm/nssm.exe"', t)
        self.assertNotIn('NSSM = ROOT + "/tools/nssm.exe"', t)


class TestSingleAccountPasswordRegistry(unittest.TestCase):
    """Один реестр паролей учёток в common.psm1 (шаг 9 плана установщика).

    Модули установщика дот-сорсятся в область оркестратора, поэтому их
    $script:PerplAccounts — отдельная переменная от той, что видит
    Get-PerplAccountPassword внутри common.psm1. Пароль, положенный шагом 01
    напрямую, терялся, и чтение уходило в ротацию пароля работающей учётки.
    """

    def test_common_owns_the_registry_and_both_accessors(self):
        t = COMMON.read_text(encoding="utf-8-sig")
        self.assertIn("function Set-PerplAccountPassword {", t)
        self.assertIn("function Get-PerplKnownAccountPassword {", t)
        self.assertIn("Get-PerplAccountPassword, Set-PerplAccountPassword, Get-PerplKnownAccountPassword", t)

    def test_only_common_touches_the_registry_variable(self):
        self.assertIn("$script:PerplAccounts", COMMON.read_text(encoding="utf-8-sig"))
        for name in ("01-accounts.ps1", "07-secrets.ps1"):
            self.assertNotIn("$script:PerplAccounts", module_text(name), name)

    def test_accounts_step_writes_through_the_accessor(self):
        t = module_text("01-accounts.ps1")
        self.assertIn("Set-PerplAccountPassword -Name $name -Password $password", t)

    def test_secrets_step_reads_without_rotation(self):
        t = module_text("07-secrets.ps1")
        self.assertIn("Get-PerplKnownAccountPassword -Name $acct", t)
        # Перенос паролей в хранилище не имеет права ротировать: в этом блоке
        # допустим только безопасный доступ, вращающий вызов остаётся для служб.
        transfer = t.split("$storedAccounts = @()", 1)[1].split("$result.account_secrets", 1)[0]
        self.assertIn("Get-PerplKnownAccountPassword", transfer)
        self.assertNotIn("Get-PerplAccountPassword", transfer)

class TestProcessHelperCarriesSecretsSafely(unittest.TestCase):
    """Окружение только дочернего процесса и stdin для секретов (решение 29.12.2026)."""

    def helper_block(self) -> str:
        t = COMMON.read_text(encoding="utf-8-sig")
        self.assertIn("function Invoke-PerplProcess {", t)
        return t.split("function Invoke-PerplProcess {", 1)[1].split("\nfunction ", 1)[0]

    def test_helper_accepts_child_environment_and_stdin(self):
        block = self.helper_block()
        self.assertIn("[hashtable]$Environment", block)
        self.assertIn("[string]$StandardInput", block)

    def test_environment_is_set_on_the_child_only(self):
        block = self.helper_block()
        self.assertIn("$psi.EnvironmentVariables[[string]$key] = [string]$Environment[$key]", block)
        self.assertNotIn("$env:", block, "окружение установщика меняться не должно")

    def test_stdin_is_written_before_closing(self):
        block = self.helper_block()
        write_at = block.index("$p.StandardInput.Write($StandardInput)")
        close_at = block.index("$p.StandardInput.Close()")
        self.assertLess(write_at, close_at)
        self.assertIn("$PSBoundParameters.ContainsKey('StandardInput')", block)

    def test_timeout_message_carries_arguments_only(self):
        block = self.helper_block()
        self.assertIn('throw "таймаут ${TimeoutSec}s: $FilePath $Arguments"', block)
        self.assertNotIn("$StandardInput", block.split("таймаут", 1)[1].split("\n", 1)[0])


class TestBatchLogonRightForProbe(unittest.TestCase):
    """Право SeBatchLogonRight для perpl_svc (живой дефект session 0, FOK 31.12.2026).

    Проба ключа приёмки 8.2 идёт разовым заданием планировщика от perpl_svc, а без
    права «Вход в качестве элемента пакетного задания» планировщик отказывает
    0x80070569 до старта задания. Право выдаётся шагом accounts и снимается откатом.
    """

    def block(self) -> str:
        t = module_text("01-accounts.ps1")
        self.assertIn("function Set-PerplBatchLogonRight {", t)
        return t.split("function Set-PerplBatchLogonRight {", 1)[1].split("\nInvoke-PerplStep -Name 'accounts'", 1)[0]

    def cycle_block(self) -> str:
        # Цикл правки политики один на пакет и живёт в common.psm1: свойства цикла —
        # выгрузка, применение, контрольная выгрузка, откат — проверяются в нём, а
        # модуль 01 держит только свой ответ и имя права.
        t = COMMON.read_text(encoding="utf-8-sig")
        self.assertIn("function Invoke-PerplUserRightPolicy {", t,
                      "нет общего цикла правки политики в common.psm1")
        return t.split("function Invoke-PerplUserRightPolicy {", 1)[1].split("\nfunction ", 1)[0]

    def test_right_is_applied_with_secedit_and_checked_by_control_export(self):
        b = self.cycle_block()
        self.assertIn("/export /cfg", b)
        self.assertIn("/configure /db", b)
        self.assertIn("/areas USER_RIGHTS", b)
        # Код возврата secedit доказательством не служит: он бывает 1 и при успехе.
        self.assertIn("контрольная выгрузка", b)
        self.assertIn("if ($Mode -eq 'add' -and -not $nowPresent) { throw", b)
        self.assertIn("if ($Mode -eq 'remove' -and $nowPresent) { throw", b)
        # Модуль 01 своего цикла не держит: он зовёт общий помощник со своим именем права.
        self.assertIn("return Invoke-PerplUserRightPolicy -Right 'SeBatchLogonRight' -Sid $Sid -Mode $Mode",
                      module_text("01-accounts.ps1"), "модуль 01 не зовёт общий цикл права")

    def test_configure_runs_silently_and_never_asks_to_overwrite(self):
        # Красное окно 31.12.2026: secedit с /overwrite в неинтерактивном задании
        # спрашивает подтверждение «losing the existing security records ... [y/n]»,
        # ответа нет, код 3, право не применяется. Проверенный рецепт E2.3 на FOK и
        # W82SIM на laptop_2 шёл с /quiet и без /overwrite: sdb каждый раз новая и
        # пустая, перезаписывать в ней нечего. Тест пинит рецепт по всем вызовам
        # /configure в общем цикле, поэтому второй вызов тоже обязан нести /quiet.
        t = self.cycle_block()
        calls = [
            line for line in t.splitlines()
            if "Invoke-PerplProcess" in line and "/configure /db" in line
        ]
        self.assertTrue(calls, "в общем цикле нет вызова secedit /configure: право не применится")
        for line in calls:
            self.assertIn("/areas USER_RIGHTS /quiet", line, (
                "вызов secedit /configure без /quiet ждёт ответа в неинтерактивном запуске: " + line.strip()
            ))
            self.assertNotIn("/overwrite", line, (
                "secedit /configure с /overwrite спрашивает подтверждение перезаписи базы: " + line.strip()
            ))
        # Свой вызов применения политики у модуля 01 не завёлся: цикл один на пакет.
        self.assertNotIn("/configure /db", module_text("01-accounts.ps1"),
                         "у модуля 01 снова свой вызов secedit /configure")

    def test_sid_comes_from_the_account_not_from_its_name(self):
        t = module_text("01-accounts.ps1")
        self.assertIn("$svcSid = [string]$svcUser.SID.Value", t)
        self.assertIn("Get-LocalUser -Name 'perpl_svc'", t)
        self.assertIn("if (-not $svcUser) { throw", t)

    def test_grant_is_idempotent_and_rollback_covers_only_a_new_grant(self):
        b = self.cycle_block()
        self.assertIn("if ($Mode -eq 'add' -and $present) { return @{ result = 'already-present'", b)
        # Откат регистрируется внутри самой выдачи, сразу после применения политики и
        # ДО контрольной проверки: красный №3 этапа 4 (FOK 31.12.2026) показал, что
        # throw проверки оставлял выданное право на узле, потому что регистрация
        # стояла после неё и до неё не доходило.
        # Откат зовёт тот же общий цикл: право то же, режим — снятие.
        undo = ("if ($Mode -eq 'add') { Register-PerplRollback -Undo { param($r, $s) $null = "
                "Invoke-PerplUserRightPolicy -Right $r -Sid $s -Mode remove } -UndoArgs @($Right, $Sid) }")
        self.assertIn(undo, b)
        self.assertLess(b.index("/configure /db"), b.index(undo), "откат регистрируется после применения политики")
        check = "# Контрольная выгрузка: она и только она решает"
        self.assertIn(check, b)
        self.assertLess(b.index(undo), b.index(check), "откат регистрируется до контрольной проверки")
        t = module_text("01-accounts.ps1")
        self.assertNotIn("if ($batch.result -eq 'added') {", t, "откат больше не зависит от исхода проверки")

    def test_journal_keeps_fact_and_length_only(self):
        t = module_text("01-accounts.ps1")
        self.assertIn("batch_logon_right = @{ result = $batch.result; entries = $batch.entries }", t)


class TestInstallWiring(unittest.TestCase):
    """Проводка модулей в install-fok.ps1: полный состав и порядок дизайна."""

    EXPECTED = [
        "00-inventory.ps1",
        "01-accounts.ps1",
        "02-python.ps1",
        "03-node.ps1",
        "04-nssm.ps1",
        "05-ngrok.ps1",
        "06-agentsecrets.ps1",
        "07-secrets.ps1",
        "12-catalog.ps1",
        "08-prefect.ps1",
        "09-engine.ps1",
        "09-bridge.ps1",
        "09-limit.ps1",
        "10-watchdogs.ps1",
        "11-tunnel.ps1",
        "13-profile.ps1",
        # Хранилище ключей узла (D92): проект до посева, оба до приёмки, которая
        # спрашивает у хранилища десять имён.
        "88-vault-project.ps1",
        "89-vault-seed.ps1",
        "90-acceptance.ps1",
        "91-acceptance-82.ps1",
    ]

    def installer_text(self) -> str:
        return (ROOT / "installer" / "fok" / "install-fok.ps1").read_text(encoding="utf-8-sig")

    def wired(self) -> list:
        t = self.installer_text()
        block = t.split("$modules = @(", 1)[1].split("\n)", 1)[0]
        names = []
        for chunk in block.split("'modules")[1:]:
            if chunk.startswith(chr(92)):
                names.append(chunk[1:].split("'", 1)[0])
        return names

    def test_every_module_is_wired_in_design_order(self):
        self.assertEqual(self.wired(), self.EXPECTED)

    def test_no_module_is_left_out_of_the_wiring(self):
        wired = set(self.wired())
        present = {p.name for p in MODULES.glob("*.ps1")}
        self.assertEqual(sorted(present - wired), [], "написанный модуль не включён в проводку")
        self.assertEqual(sorted(wired - present), [])

    def test_catalog_precedes_services_that_need_its_files(self):
        order = self.wired()
        catalog = order.index("12-catalog.ps1")
        for name in ("08-prefect.ps1", "09-engine.ps1", "09-bridge.ps1", "10-watchdogs.ps1", "11-tunnel.ps1"):
            self.assertLess(catalog, order.index(name), f"12-catalog должен идти до {name}")

    def test_secrets_precede_prefect_for_the_vault_wrapper(self):
        order = self.wired()
        self.assertLess(order.index("07-secrets.ps1"), order.index("08-prefect.ps1"))
        self.assertLess(order.index("06-agentsecrets.ps1"), order.index("07-secrets.ps1"))

    def test_stale_wiring_note_is_gone(self):
        t = self.installer_text()
        self.assertNotIn("в массив проводки они не входят", t)


class TestSupplyFromPinnedInputs(unittest.TestCase):
    """Снабжение из закреплённых входов: пины манифеста, файлы пинов, сборка на месте."""

    def entry(self, name: str) -> dict:
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        return manifest["entries"][name]

    def test_pin_inputs_match_their_fingerprints(self):
        for name in ("agentsecrets-cli", "opencode-mcp", "mcp-proxy"):
            e = self.entry(name)
            path = ROOT / e["inputs_path"].replace("\\", "/")
            raw = path.read_bytes()
            self.assertEqual(len(raw), e["inputs_size_bytes"], name)
            self.assertEqual(hashlib.sha256(raw).hexdigest().upper(), e["inputs_sha256"], name)

    def test_pin_inputs_carry_the_manifest_versions(self):
        pins = json.loads((ROOT / "requirements" / "package.json").read_text(encoding="utf-8"))
        deps = pins["dependencies"]
        self.assertEqual(deps["@the-17/agentsecrets"], self.entry("agentsecrets-cli")["version"])
        self.assertEqual(deps["opencode-mcp"], self.entry("opencode-mcp")["version"])
        req = (ROOT / "requirements" / "mcp-proxy.txt").read_text(encoding="utf-8")
        self.assertIn("mcp-proxy==" + self.entry("mcp-proxy")["version"], req)

    def test_opencode_is_pinned_to_the_verified_archive(self):
        e = self.entry("opencode")
        self.assertEqual(e["version"], "2.6.4")
        self.assertEqual(e["archive_url"], "https://github.com/anomalyco/opencode/releases/download/v2.6.4/opencode-windows-x64.zip")
        self.assertEqual(e["archive_size_bytes"], 130741810)
        self.assertEqual(e["archive_sha256"], "7C4144022253C815081F220C9A41EC1DD0177F731B3C82A433D581AEA9D7B760")
        self.assertEqual(e["size_bytes"], 272583048)
        self.assertEqual(e["sha256"], "4731E1EBAA0BD111C0BC746C0E1336606F438A83A06D9AB727B8402810793EF7")
        self.assertIn("--version", e["note"])
        self.assertIn("1.4.4", e["note"])

    def test_agentsecrets_cli_is_pinned_to_npm_integrity(self):
        e = self.entry("agentsecrets-cli")
        self.assertEqual(e["npm_package"], "@the-17/agentsecrets")
        self.assertEqual(e["npm_tarball"], "https://registry.npmjs.org/@the-17/agentsecrets/-/agentsecrets-3.4.0.tgz")
        self.assertEqual(e["npm_integrity"], "sha512-cZqHKyBbMAIwSoYTR7HzwirGWkRLC0VLAz082hPKaLr5CczgH7S8Apl8aJ7zDMaKbjU5pJf6Zo8r77UMnme0Qg==")

    def test_opencode_mcp_is_pinned_to_npm_integrity(self):
        e = self.entry("opencode-mcp")
        self.assertEqual(e["version"], "4.0.0")
        self.assertEqual(e["npm_package"], "opencode-mcp")
        self.assertEqual(e["npm_integrity"], "sha512-s/zuOaxBfk7GvtZsf/AmyW1wpiDZcHdoOeChG9poUqPO16sE1snGoRWShRlz1SIxAI47lMDtuIamIzZdq7StRQ==")
        self.assertEqual(e["npm_shasum"], "dbd7044b82603c137b8e35a5e7598cd212be4418")

    def test_mcp_proxy_is_pinned_to_the_pypi_wheel(self):
        e = self.entry("mcp-proxy")
        self.assertEqual(e["version"], "0.15.2")
        self.assertEqual(e["pypi_wheel_size_bytes"], 41414)
        self.assertEqual(e["pypi_wheel_sha256"], "2852C15356310E746E0CA4B8B90D55077B52D6F0E34320B4BBAADBEA5024BAC2")
        self.assertTrue(e["pypi_wheel_url"].startswith("https://files.pythonhosted.org/packages/"))

    def test_engine_supplies_the_binary_from_the_pinned_archive(self):
        t = module_text("09-engine.ps1")
        self.assertIn("Assert-PerplArchiveEntry -Entry $e -Name 'opencode'", t)
        self.assertIn("$e.archive_url", t)
        self.assertIn("$e.archive_size_bytes", t)
        self.assertIn("$e.archive_sha256", t)
        self.assertIn("Expand-Archive", t)
        self.assertIn("opencode.exe is absent in the archive", t)
        self.assertIn("opencode.exe from the archive does not match the manifest", t)
        self.assertIn("Register-PerplRollback", t)
        self.assertLess(t.index("Expand-Archive"), t.index("Install-PerplCmdService"))

    def test_engine_installs_agentsecrets_cli_from_the_npm_pin(self):
        t = module_text("09-engine.ps1")
        self.assertIn("$m.manifest.entries.'agentsecrets-cli'", t)
        self.assertIn("Assert-PerplPinEntry -Entry $cliEntry -Name 'agentsecrets-cli'", t)
        self.assertIn("Get-PerplJsonPin", t)
        self.assertIn("Install-PerplNpmTree", t)
        self.assertLess(t.index("Install-PerplNpmTree"), t.index("Install-PerplCmdService"))

    def test_bridge_builds_the_proxy_venv_from_the_pinned_requirements(self):
        t = module_text("09-bridge.ps1")
        self.assertIn("$m.manifest.entries.'mcp-proxy'", t)
        self.assertIn("Assert-PerplPinnedInput -Root $root -Entry $proxyEntry -Name 'mcp-proxy'", t)
        self.assertIn("Get-PerplPinnedVersion -RequirementsPath $proxyReq -Package 'mcp-proxy'", t)
        self.assertIn("-m pip install", t)
        self.assertIn("mcp_proxy-", t)
        self.assertLess(t.index("-m pip install"), t.index("Install-PerplCmdService"))

    def test_mcp_proxy_requirements_lock_the_whole_tree(self):
        # pip --require-hashes refuses a tree where any requirement lacks a
        # hash, so every package line must carry at least one sha256 and no
        # range may stay open.
        raw = (ROOT / "requirements" / "mcp-proxy.txt").read_bytes()
        self.assertTrue(all(byte < 128 for byte in raw), "requirements file is not ASCII")
        text = raw.decode("ascii")
        packages = []
        hashes = 0
        for line in text.split("\n"):
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            if stripped.startswith("--hash=sha256:"):
                digest = stripped[len("--hash=sha256:"):].rstrip(" \\")
                self.assertRegex(digest, r"^[0-9a-f]{64}$")
                hashes += 1
                continue
            self.assertTrue(line.endswith(" \\"), f"requirement without continuation: {line}")
            name, _, version = stripped.rstrip(" \\").partition("==")
            self.assertRegex(name, r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
            self.assertRegex(version, r"^[0-9][^\s]*$")
            packages.append(name)
        self.assertEqual(len(packages), len(set(packages)), "duplicate pin in the tree")
        self.assertGreaterEqual(len(packages), 30, "tree looks truncated")
        self.assertGreaterEqual(hashes, len(packages), "a package carries no hash")
        self.assertEqual(packages.count("mcp-proxy"), 1)
        self.assertIn("mcp-proxy==0.15.2", text)
        self.assertNotIn(">=", text)
        self.assertNotIn(" mcp-proxy ;", text)

    def test_bridge_installs_the_proxy_with_require_hashes(self):
        t = module_text("09-bridge.ps1")
        self.assertIn("--require-hashes", t)
        self.assertLess(t.index("--require-hashes"), t.index("Install-PerplCmdService"))

    def test_proxy_hash_generator_is_stored_and_deterministic(self):
        path = ROOT / "tools" / "gen-mcp-proxy-hashes.py"
        raw = path.read_bytes()
        self.assertTrue(all(byte < 128 for byte in raw), "generator is not ASCII")
        text = raw.decode("ascii")
        self.assertIn("pypi.org/pypi/", text)
        self.assertIn("--check", text)
        self.assertIn("win_amd64", text)
        self.assertIn("manylinux2014_x86_64", text)
        self.assertIn("no silent platform branch is allowed", text)

    def test_bridge_installs_opencode_mcp_from_the_npm_pin(self):
        t = module_text("09-bridge.ps1")
        self.assertIn("$m.manifest.entries.'opencode-mcp'", t)
        self.assertIn("Assert-PerplPinEntry -Entry $mcpEntry -Name 'opencode-mcp'", t)
        self.assertIn("Install-PerplNpmTree", t)
        self.assertLess(t.index("Install-PerplNpmTree"), t.index("Install-PerplCmdService"))

    def test_common_defines_and_exports_the_pin_helpers(self):
        t = COMMON.read_text(encoding="utf-8-sig")
        for fn in ("Assert-PerplPinEntry", "Assert-PerplPinnedInput", "Get-PerplJsonPin", "Install-PerplNpmTree"):
            self.assertIn("function " + fn + " {", t)
            self.assertIn(fn, t.split("Export-ModuleMember -Function")[1])


def _pwsh() -> str | None:
    """Путь к PowerShell 7, если он есть в окружении прогона тестов."""
    import shutil

    found = shutil.which("pwsh")
    if found:
        return found
    fallback = Path("/tmp/pwsh/pwsh")
    return str(fallback) if fallback.exists() else None


def _ps_literal(value) -> str:
    """Литерал PowerShell для простого значения: строки, числа, флаги, списки, хэши."""
    if value is None:
        return "$null"
    if isinstance(value, bool):
        return "$true" if value else "$false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        return "'" + value.replace("'", "''") + "'"
    if isinstance(value, list):
        return "@(" + ", ".join(_ps_literal(item) for item in value) + ")"
    if isinstance(value, dict):
        return "@{" + "; ".join(f"{k} = {_ps_literal(v)}" for k, v in value.items()) + "}"
    raise TypeError(f"нет литерала для {type(value)!r}")


class TestNodeProfileWriter(unittest.TestCase):
    """Сборщик профиля узла (шаг 17): живая сборка, схема, отказ от выдумок."""

    SCHEMA = ROOT / "docs" / "perpl-profil-uzla-schema.json"

    # Фиктивные значения: форма настоящая, значения вымышленные намеренно,
    # чтобы тест не зависел от узла и ничего узлового в репозиторий не тянул.
    FACTS = {
        "profile_version": "1.0.0",
        "host_id": "test-node",
        "roles": ["opencode-engine", "mcp-bridge", "agentsecrets"],
        "accounts": [
            {
                "account": "perpl_eng",
                "sid": "S-1-5-21-1111111111-2222222222-3333333333-1001",
                "purpose": "opencode engine runtime",
                "service": True,
            },
            {
                "account": "pplx_svc",
                "sid": "S-1-5-21-1111111111-2222222222-3333333333-1002",
                "purpose": "AgentSecrets services",
                "service": True,
                "notes": "fictive",
            },
        ],
        "service_map": [
            {
                "component": "opencode-engine",
                "service_name": "perpl-engine",
                "account_sid": "S-1-5-21-1111111111-2222222222-3333333333-1001",
                "autostart": True,
            },
            {
                "component": "agentsecrets",
                "service_name": "AgentSecretsKeychain",
                "account_sid": "S-1-5-21-1111111111-2222222222-3333333333-1002",
                "autostart": True,
                "note": "fictive",
            },
        ],
        "paths": {
            "install_root": "C:\\Perpl_test",
            "secrets": "C:\\Perpl_test\\state\\secrets",
        },
        "ports": [
            {"port": 4096, "protocol": "tcp", "component": "opencode-engine", "exposure": "local"},
            {"port": 5985, "protocol": "tcp", "component": "ngrok-control", "exposure": "lan", "note": "fictive"},
        ],
        "process_multiplicity": [
            {"component": "opencode-engine", "allowed_instances": 1, "purpose": "single engine"},
        ],
        "task_allowlist": [
            {"task_path": "\\", "task_name": "PerplInitdb", "decision": "KEEP"},
        ],
        "secret_names": ["API_KEY", "BRIDGE_TOKEN"],
        "valid_until": "2027-03-29T00:00:00Z",
        "owner_approval": {"status": "PENDING", "approved_by": "owner", "approved_at": None},
    }

    def module(self) -> str:
        return module_text("13-profile.ps1")

    def run_ps(self, body: str) -> str:
        """Выполняет тело PowerShell с импортированным common.psm1, возвращает stdout."""
        import subprocess
        import tempfile

        pwsh = _pwsh()
        if pwsh is None:
            self.skipTest("pwsh недоступен: живая сборка профиля не проверяется")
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
            self.fail(f"pwsh вернул {proc.returncode}: {proc.stderr.strip()[:500]}")
        return proc.stdout

    def test_module_is_pure_ascii(self):
        raw = (MODULES / "13-profile.ps1").read_bytes()
        self.assertEqual([b for b in raw if b > 0x7F], [], "пакетный код .ps1 обязан быть чистым ASCII")

    def test_profile_is_written_under_state_and_never_into_repo(self):
        t = self.module()
        self.assertIn(r"node_profile = (Join-Path $root 'state\perpl-profil-uzla.json')", t)
        self.assertIn("[string]$paths['node_profile']", t)
        self.assertIn("[System.IO.File]::WriteAllText($target", t)
        self.assertNotIn("Join-Path $root 'docs", t, "профиль не пишется в каталоги репозитория")

    def test_sids_come_from_the_node_not_from_the_module(self):
        t = self.module()
        self.assertNotIn("S-1-5-21", t, "SID учётных записей узла не может быть литералом модуля")
        self.assertIn("Get-LocalUser -Name $name", t)
        self.assertIn("Get-CimInstance Win32_Service -Filter", t)
        self.assertIn("$acct.Translate([System.Security.Principal.SecurityIdentifier])", t)

    def test_secret_values_are_never_read_only_names(self):
        t = self.module()
        self.assertIn("-Filter '*.bin'", t)
        self.assertIn("$_.BaseName", t)
        self.assertNotIn("Get-Content -LiteralPath $secretFile", t)

    def test_writer_uses_the_shared_builder_with_all_schema_fields(self):
        t = self.module()
        self.assertIn("New-PerplNodeProfile -Facts $facts", t)
        schema = json.loads(self.SCHEMA.read_text(encoding="utf-8"))
        for field in schema["required"]:
            self.assertIn(f"        {field} ", t, f"поле {field} не заполняется сборщиком")
        common = COMMON.read_text(encoding="utf-8-sig")
        self.assertIn("function New-PerplNodeProfile {", common)
        self.assertIn("New-PerplNodeProfile", common.split("Export-ModuleMember -Function")[1])

    def test_writer_refuses_to_run_on_an_incomplete_install(self):
        t = self.module()
        self.assertIn('throw "profile: local account $name is absent, install is incomplete"', t)
        self.assertIn("if (-not $svc) { continue }", t)
        self.assertIn("if ($serviceMap.Count -eq 0) { throw 'profile: no stack service is installed, install is incomplete' }", t)

    def test_builder_output_passes_the_registered_schema(self):
        from jsonschema import Draft7Validator

        body = f"$facts = {_ps_literal(self.FACTS)}\n"
        body += "$profile = New-PerplNodeProfile -Facts $facts\n"
        body += "$profile | ConvertTo-Json -Depth 8\n"
        doc = json.loads(self.run_ps(body))
        schema = json.loads(self.SCHEMA.read_text(encoding="utf-8"))
        validator = Draft7Validator(schema, format_checker=Draft7Validator.FORMAT_CHECKER)
        errors = sorted(validator.iter_errors(doc), key=lambda e: list(e.path))
        self.assertEqual([e.message for e in errors], [], "документ профиля расходится со схемой")
        # Ничего не выдумано: значения вернулись ровно те, что дали на вход.
        self.assertEqual([a["sid"] for a in doc["accounts"]], [a["sid"] for a in self.FACTS["accounts"]])
        self.assertEqual(doc["host_id"], self.FACTS["host_id"])
        self.assertEqual(sorted(doc["secret_names"]), sorted(self.FACTS["secret_names"]))
        self.assertEqual([p["port"] for p in doc["ports"]], [p["port"] for p in self.FACTS["ports"]])
        self.assertIsNone(doc["owner_approval"]["approved_at"])

    def test_builder_refuses_missing_and_invalid_values(self):
        cases = {
            "no-valid-until": ("valid_until", "fact 'valid_until' is missing"),
            "no-sid": ("accounts", "fact 'sid' is missing"),
            "bad-sid": ("bad-sid", "accounts[].sid has an unexpected format"),
            "port-range": ("port-range", "ports[].port is out of range"),
            "secret-lower": ("secret-lower", "secret_names[] has an unexpected format"),
            "approved-without-date": ("approved-without-date", "approved_at is required unless status is PENDING"),
            "pending-with-date": ("pending-with-date", "approved_at must be null while status is PENDING"),
        }
        body = "function Try-Profile([string]$Name, [hashtable]$Facts) {\n"
        body += "  try { $null = New-PerplNodeProfile -Facts $Facts; Write-Output \"NOFAIL $Name\" }\n"
        body += "  catch { Write-Output (\"FAIL \" + $Name + ' :: ' + $_.Exception.Message) }\n}\n"
        for name, (mutation, _) in cases.items():
            facts = json.loads(json.dumps(self.FACTS))
            if mutation == "valid_until":
                facts.pop("valid_until")
            elif mutation == "accounts":
                facts["accounts"] = [{"account": "perpl_eng", "purpose": "p", "service": True}]
            elif mutation == "bad-sid":
                facts["accounts"][0]["sid"] = "1001"
            elif mutation == "port-range":
                facts["ports"][0]["port"] = 70000
            elif mutation == "secret-lower":
                facts["secret_names"] = ["lower"]
            elif mutation == "approved-without-date":
                facts["owner_approval"] = {"status": "APPROVED", "approved_by": "owner", "approved_at": None}
            elif mutation == "pending-with-date":
                facts["owner_approval"] = {"status": "PENDING", "approved_by": "owner", "approved_at": "2027-01-01T00:00:00Z"}
            body += f"Try-Profile '{name}' {_ps_literal(facts)}\n"
        out = self.run_ps(body)
        self.assertNotIn("NOFAIL", out, "сборщик принял негодные данные")
        for name, (_, expected) in cases.items():
            line = [ln for ln in out.splitlines() if ln.startswith(f"FAIL {name} ::")]
            self.assertEqual(len(line), 1, f"случай {name} не отработал: {out}")
            self.assertIn(expected, line[0], f"случай {name} упал с чужим сообщением")


class TestWatchdogPrefectProbe(unittest.TestCase):
    """Сторож FOK проверяет живость Prefect по /api/health.

    На Prefect 3.x корень /api отвечает 404, а набор кодов живости в стороже
    (200/401/403/405) кода 404 не содержит: проверка Prefect не могла быть
    зелёной. Живой замер 29.12.2026: /api -> 404, /api/health -> 200.
    """

    def test_prefect_probe_uses_health_path(self):
        t = (ROOT / "tools" / "watchdog-fok.ps1").read_bytes().decode("utf-8-sig")
        self.assertIn("http://127.0.0.1:4200/api/health", t)
        self.assertNotIn("'http://127.0.0.1:4200/api'", t)


class TestEngineKeychainServiceDependency(unittest.TestCase):
    """Порядок «движок после хранилища» держится механизмом ОС, а не проверкой при установке.

    Инцидент 01.01.2027 на laptop_2: после ребута perpl-engine поднялся, а провайдер
    отвечал 401 Authentication Fails (governor) — ключ не дошёл до движка при старте.
    Живой снимок узла (installer/fok/stack-services-lock.json, поле depend_on_service)
    у perpl-engine пуст: порядок держался только проверкой модуля 09 в момент
    установки, а после перезагрузки службы поднимает Windows.
    """

    ENGINE = ROOT / "installer" / "fok" / "modules" / "09-engine.ps1"

    def read(self, path: Path) -> str:
        return path.read_bytes().decode("utf-8-sig")

    def test_the_step_writes_the_dependency_after_the_service_exists(self):
        t = self.read(self.ENGINE)
        call = "Set-PerplServiceDependency -NssmPath $nssm -ServiceName $name -DependsOn 'AgentSecretsKeychain'"
        self.assertIn(call, t, "шаг движка не пишет зависимость службы")
        created = t.index("Install-PerplCmdService -NssmPath $nssm -ServiceName $name")
        self.assertLess(created, t.index(call), "зависимость пишется до создания службы")
        self.assertIn("$result.depend_on = 'AgentSecretsKeychain'", t)
        self.assertIn("$result.depend_on_state = [string]$dep.state", t)

    def test_helper_writes_through_nssm_and_reads_it_back(self):
        t = self.read(COMMON)
        self.assertIn("function Set-PerplServiceDependency", t)
        self.assertIn("function Get-PerplNssmDependOn", t)
        self.assertIn("$argv = @('set', $ServiceName, 'DependOnService') + $want", t)
        self.assertIn(
            'if ($LASTEXITCODE -ne 0) { throw "nssm set DependOnService для $ServiceName вернул $LASTEXITCODE" }',
            t,
        )
        self.assertIn("if (-not ($after -contains $DependsOn)) { throw", t)
        export = t.split("Export-ModuleMember -Function")[1]
        self.assertIn("Set-PerplServiceDependency", export)
        self.assertIn("Get-PerplNssmDependOn", export)

    def test_helper_is_idempotent_and_keeps_existing_dependencies(self):
        t = self.read(COMMON)
        self.assertIn(
            "if ($before -contains $DependsOn) { return @{ state = 'present'; dependencies = $before } }",
            t,
            "повторный прогон переписывал бы уже стоящую зависимость",
        )
        self.assertIn("$want = @($before + $DependsOn)", t, "существующие зависимости затирались бы")


class TestEngineDependencyLive(unittest.TestCase):
    """Живой прогон записи зависимости на подставном nssm.

    nssm подменяется скриптом, который держит состояние в файле: проверяется сама
    логика шага — запись, идемпотентность, сохранение чужих зависимостей и красное
    при несошедшемся обратном чтении. Настоящий nssm.exe здесь не запускается.
    """

    def _stub(self, tmp: Path):
        stub = tmp / "nssm"
        stub.write_text(
            "#!/bin/bash\n"
            'cmd="$1"; state="$NSSM_STUB_STATE"\n'
            'case "$cmd" in\n'
            # Настоящий nssm отвечает в UTF-16LE: подставной обязан писать те же байты,
            # иначе чтение через Unicode-кодировку консоли видит разряженную строку.
            '  get) cat "$state" 2>/dev/null | iconv -f UTF-8 -t UTF-16LE; exit 0;;\n'
            "  set) shift 3\n"
            '       if [ -n "$NSSM_STUB_IGNORE_WRITE" ]; then exit 0; fi\n'
            '       : > "$state"\n'
            '       for n in "$@"; do printf "%s\\n" "$n" >> "$state"; done\n'
            "       exit 0;;\n"
            "esac\n"
            "exit 3\n",
            encoding="utf-8",
        )
        stub.chmod(0o755)
        state = tmp / "state"
        state.write_text("", encoding="utf-8")
        return stub, state

    def _run(self, body: str, stub: Path, state: Path, ignore_write: bool = False) -> str:
        import subprocess
        import tempfile

        pwsh = _pwsh()
        if pwsh is None:
            self.skipTest("pwsh недоступен: живая запись зависимости не проверяется")
        if os.name != "posix":
            self.skipTest("подставной nssm — скрипт bash: живая проверка только на posix")
        script = "$ErrorActionPreference = 'Stop'\n"
        script += f"Import-Module '{COMMON}' -Force\n"
        script += body
        env = dict(os.environ)
        env["NSSM_STUB_STATE"] = str(state)
        env["NSSM_STUB_IGNORE_WRITE"] = "1" if ignore_write else ""
        with tempfile.TemporaryDirectory() as tmp2:
            path = Path(tmp2) / "dep.ps1"
            path.write_text(script, encoding="utf-8")
            proc = subprocess.run(
                [pwsh, "-NoProfile", "-File", str(path)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
                check=False,
                env=env,
            )
        if proc.returncode != 0:
            self.fail(f"pwsh вернул {proc.returncode}: {proc.stderr.strip()[:500]}")
        return proc.stdout

    def _body(self, stub: Path) -> str:
        return (
            f"$nssm = '{stub}'\n"
            "$r1 = Set-PerplServiceDependency -NssmPath $nssm -ServiceName perpl-engine -DependsOn AgentSecretsKeychain\n"
            "Write-Output ('R1 ' + $r1.state + ' ' + ($r1.dependencies -join ','))\n"
            "$r2 = Set-PerplServiceDependency -NssmPath $nssm -ServiceName perpl-engine -DependsOn AgentSecretsKeychain\n"
            "Write-Output ('R2 ' + $r2.state + ' ' + ($r2.dependencies -join ','))\n"
        )

    def test_write_then_present_on_the_second_run(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            stub, state = self._stub(Path(tmp))
            out = self._run(self._body(stub), stub, state)
        self.assertIn("R1 written AgentSecretsKeychain", out, out)
        self.assertIn("R2 present AgentSecretsKeychain", out, out)

    def test_existing_dependency_survives_the_write(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            stub, state = self._stub(Path(tmp))
            state.write_text("OtherSvc\n", encoding="utf-8")
            out = self._run(self._body(stub), stub, state)
        self.assertIn("R1 written OtherSvc,AgentSecretsKeychain", out, out)

    def test_read_back_mismatch_is_red(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            stub, state = self._stub(Path(tmp))
            body = (
                f"$nssm = '{stub}'\n"
                "try { $null = Set-PerplServiceDependency -NssmPath $nssm -ServiceName perpl-engine -DependsOn AgentSecretsKeychain;"
                " Write-Output 'NOFAIL' } catch { Write-Output ('THROW ' + $_.Exception.Message) }\n"
            )
            out = self._run(body, stub, state, ignore_write=True)
        self.assertNotIn("NOFAIL", out, "несошедшееся обратное чтение принято как успех")
        self.assertIn("THROW", out, out)
        self.assertIn("AgentSecretsKeychain", out, out)


class TestWatchdogEngineModelAuthProbe(unittest.TestCase):
    """Сторож проверяет модельную авторизацию движка живым ответом модели.

    Инцидент 01.01.2027: порт 4096 слушается, но провайдер отвечает 401
    Authentication Fails (governor) — проба порта такой отказ не видит, а канал
    лежит. Проба редкая (раз в 15 минут), отказ auth/401 перезапускает движок не
    чаще раза в 30 минут, отказ другого класса — только журнал.
    """

    FOK = ROOT / "tools" / "watchdog-fok.ps1"
    LAPTOP = ROOT / "tools" / "watchdog.ps1"
    FUNCTIONS = ("Test-StampOlderThan", "Test-ModelAuthFailure", "Invoke-EngineModelAuthProbe")

    def read(self, path: Path) -> str:
        return path.read_bytes().decode("utf-8-sig")

    def function_text(self, path: Path, name: str) -> str:
        t = self.read(path)
        return t.split("function " + name, 1)[1].split("\n}\n", 1)[0]

    def test_probe_is_rare_and_restarts_only_on_auth(self):
        for path in (self.FOK, self.LAPTOP):
            t = self.read(path)
            self.assertIn("[int]$IntervalMinutes = 15", t, f"{path.name}: проба не редкая")
            self.assertIn("[int]$RestartMinutes = 30", t, f"{path.name}: нет защиты от шторма")
            self.assertIn("[int]$BootGraceMinutes = 5", t, f"{path.name}: нет boot grace")
            self.assertIn("MODELAUTH skip=boot_grace", t)
            self.assertIn("MODELAUTH skip=no_credentials", t)
            self.assertIn("MODELAUTH ok", t)
            self.assertIn("MODELAUTH fail kind=auth", t)
            self.assertIn("SKIP engine reason=model_auth_storm", t)
            self.assertIn("RESTART engine reason=model_auth", t)

    def test_probe_never_prints_the_password(self):
        for path in (self.FOK, self.LAPTOP):
            t = self.read(path)
            for line in t.splitlines():
                if "WLog" in line or "Write-Output" in line:
                    self.assertNotIn("$pw", line, f"{path.name}: значение ключа попадает в журнал: {line}")
            self.assertIn("$pw = [Environment]::GetEnvironmentVariable('OPENCODE_SERVER_PASSWORD')", t)

    def test_probe_walks_the_live_engine_path(self):
        t = self.read(self.FOK)
        self.assertIn("/api/session') -Method Post", t)
        self.assertIn("/prompt') -Method Post", t)
        self.assertIn("/message') -Method Get", t)
        self.assertIn('{"text":"ping"}', t)

    def test_both_watchdogs_carry_the_same_probe(self):
        for name in self.FUNCTIONS:
            self.assertEqual(
                self.function_text(self.FOK, name),
                self.function_text(self.LAPTOP, name),
                f"{name}: сторожа разошлись, зеркало нарушено",
            )

    def test_probe_is_wired_into_the_pass(self):
        self.assertIn("    $null = Invoke-EngineModelAuthProbe\n    return $healthy", self.read(self.FOK))
        self.assertIn(
            "$null = Invoke-EngineModelAuthProbe -Target (GetTarget 'engine')",
            self.read(self.LAPTOP),
        )


class TestWatchdogEngineModelAuthProbeLive(unittest.TestCase):
    """Живой прогон пробы против подставного движка: те же функции из сторожа.

    Подставной движок отвечает по форме живого 2.6.4 (сессия, сообщение, ответ
    ассистента с error.message). Проверяется решение сторожа: ответ модели —
    зелёно, auth/401 — перезапуск, сетевой отказ — только журнал, недавний
    перезапуск — SKIP, отсутствие ключа — SKIP.
    """

    def _functions(self) -> str:
        t = (ROOT / "tools" / "watchdog-fok.ps1").read_bytes().decode("utf-8-sig")
        out = ""
        for name in ("Test-StampOlderThan", "Test-ModelAuthFailure", "Invoke-EngineModelAuthProbe"):
            out += "function " + name + t.split("function " + name, 1)[1].split("\n}\n", 1)[0] + "\n}\n"
        return out

    def _server(self, mode: str):
        import threading
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _send(self, code, obj):
                body = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                self.rfile.read(n)
                if mode == "http500":
                    return self._send(500, {"error": "boom"})
                if self.path == "/api/session":
                    return self._send(200, {"data": {"id": "s1"}})
                if self.path.endswith("/prompt"):
                    return self._send(200, {"data": {"ok": True}})
                return self._send(404, {})

            def do_GET(self):
                if self.path.endswith("/message"):
                    if mode == "auth":
                        return self._send(200, {"data": [{"type": "assistant", "error": {
                            "message": "Authentication Fails (governor) (request_id: 2f4ec411) 401"}, "content": []}]})
                    if mode == "other_error":
                        return self._send(200, {"data": [{"type": "assistant",
                                                          "error": {"message": "Connection timed out after 30s"},
                                                          "content": []}]})
                    return self._send(200, {"data": [{"type": "assistant", "content": [
                        {"type": "text", "text": "PONG"}]}]})
                return self._send(404, {})

            def do_DELETE(self):
                return self._send(200, {"data": {}})

        srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        return srv, srv.server_address[1]

    def _run(self, mode: str, password: bool = True, stamps=None, extra: str = "") -> str:
        import subprocess
        import tempfile

        pwsh = _pwsh()
        if pwsh is None:
            self.skipTest("pwsh недоступен: живая проба движка не проверяется")
        srv, port = self._server(mode)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                state = Path(tmp) / "state"
                state.mkdir()
                for name, value in (stamps or {}).items():
                    (state / name).write_text(value, encoding="utf-8")
                script = "$ErrorActionPreference = 'Stop'\n"
                script += f"$stateDir = '{state}'\n"
                script += "$Check = $false\n"
                script += "function WLog($m) { Write-Output ('LOG ' + $m) }\n"
                script += self._functions()
                script += (
                    f"Invoke-EngineModelAuthProbe -Api 'http://127.0.0.1:{port}' -AnswerTimeoutSec 10 {extra}\n"
                )
                path = Path(tmp) / "probe.ps1"
                path.write_text(script, encoding="utf-8")
                env = dict(os.environ)
                env.pop("OPENCODE_SERVER_PASSWORD", None)
                if password:
                    env["OPENCODE_SERVER_PASSWORD"] = "probepassword-not-printed"
                proc = subprocess.run(
                    [pwsh, "-NoProfile", "-File", str(path)],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=180,
                    check=False,
                    env=env,
                )
        finally:
            srv.shutdown()
            srv.server_close()
        if proc.returncode != 0:
            self.fail(f"pwsh вернул {proc.returncode}: {proc.stderr.strip()[:500]}")
        self.assertNotIn("probepassword-not-printed", proc.stdout + proc.stderr, "значение ключа попало в вывод")
        return proc.stdout

    def test_model_answer_is_green(self):
        out = self._run("ok")
        self.assertIn("MODELAUTH ok", out, out)

    def test_auth_failure_restarts_the_engine(self):
        out = self._run("auth")
        self.assertIn("MODELAUTH fail kind=auth", out, out)
        self.assertIn("engine reason=model_auth", out, "по отказу авторизации перезапуск не назначен")

    def test_recent_restart_blocks_the_storm(self):
        import datetime

        stamp = (datetime.datetime.now() - datetime.timedelta(minutes=1)).isoformat()
        out = self._run("auth", stamps={"watchdog-engine-model-restart.txt": stamp})
        self.assertIn("SKIP engine reason=model_auth_storm", out, out)
        self.assertNotIn("RESTART engine reason=model_auth", out, out)

    def test_old_restart_stamp_allows_the_restart(self):
        import datetime

        stamp = (datetime.datetime.now() - datetime.timedelta(minutes=31)).isoformat()
        out = self._run("auth", stamps={"watchdog-engine-model-restart.txt": stamp})
        self.assertNotIn("SKIP engine reason=model_auth_storm", out, out)
        self.assertIn("engine reason=model_auth", out, out)

    def test_other_failure_is_logged_without_a_restart(self):
        out = self._run("other_error")
        self.assertIn("MODELAUTH fail kind=model_error", out, out)
        self.assertNotIn("reason=model_auth", out, "сетевой отказ не должен перезапускать движок")

    def test_unreachable_engine_is_logged_without_a_restart(self):
        out = self._run("http500")
        self.assertIn("MODELAUTH fail kind=engine_noanswer", out, out)
        self.assertNotIn("reason=model_auth", out)

    def test_no_password_skips_the_probe(self):
        out = self._run("ok", password=False)
        self.assertIn("MODELAUTH skip=no_credentials", out, out)

    def test_probe_is_not_more_often_than_fifteen_minutes(self):
        import datetime

        stamp = (datetime.datetime.now() - datetime.timedelta(minutes=5)).isoformat()
        out = self._run("ok", stamps={"watchdog-engine-model-probe.txt": stamp})
        self.assertNotIn("MODELAUTH", out, "проба пошла раньше 15 минут")

    def test_boot_grace_skips_the_probe(self):
        out = self._run("ok", extra="-BootGraceMinutes 1000")
        self.assertIn("MODELAUTH skip=boot_grace", out, out)

    def test_classifier_separates_auth_from_network(self):
        import subprocess
        import tempfile

        pwsh = _pwsh()
        if pwsh is None:
            self.skipTest("pwsh недоступен: разбор класса отказа не проверяется")
        script = "$ErrorActionPreference = 'Stop'\n" + self._functions() + (
            "foreach ($s in @('Authentication Fails (governor) (request_id: x)', '401 Unauthorized',"
            " 'Connection timed out after 30s', 'network unreachable')) {"
            " Write-Output ($s + ' => ' + (Test-ModelAuthFailure $s)) }\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cls.ps1"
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
        self.assertEqual(proc.returncode, 0, proc.stderr[:500])
        out = proc.stdout
        self.assertIn("Authentication Fails (governor) (request_id: x) => True", out)
        self.assertIn("401 Unauthorized => True", out)
        self.assertIn("Connection timed out after 30s => False", out)
        self.assertIn("network unreachable => False", out)


class TestModuleListMatchesPackage(unittest.TestCase):
    """Список модулей оркестратора, каталог modules и состав пакета — один и тот же набор.

    Шаг 19 плана, сценарий «отсутствие компонентов пакета»: модуль, забытый в списке
    оркестратора, не установится, а модуль, забытый в пакете, уронит установку на нём.
    Сборщик берёт состав модулей из индекса git (находка Н6), поэтому первоисточник
    состава — git ls-files; проверяется равенство трёх сторон и отсутствие дублей в списке.
    """

    ORCHESTRATOR = ROOT / "installer" / "fok" / "install-fok.ps1"
    BUILDER = ROOT / "tools" / "build-fok-package.ps1"

    def orchestrator_modules(self) -> list[str]:
        lines = self.ORCHESTRATOR.read_text(encoding="utf-8-sig").splitlines()
        start = [i for i, line in enumerate(lines) if "$modules = @(" in line][0]
        block = []
        for line in lines[start + 1:]:
            if line.strip() == ")":
                break
            block.append(line)
        return re.findall(r"'modules\\([^']+)'", "\n".join(block))

    def test_list_equals_directory(self):
        listed = sorted(self.orchestrator_modules())
        on_disk = sorted(p.name for p in MODULES.glob("*.ps1"))
        self.assertEqual(listed, on_disk, "список модулей оркестратора расходится с каталогом modules")

    def test_list_has_no_duplicates(self):
        listed = self.orchestrator_modules()
        self.assertEqual(len(listed), len(set(listed)), "модуль указан в списке дважды")

    def test_package_takes_every_module_from_the_git_index(self):
        build = self.BUILDER.read_text(encoding="utf-8-sig")
        self.assertIn("$modulePrefix = 'installer/fok/modules/'", build)
        self.assertIn("foreach ($rel in @($trackedFiles | Where-Object { $_.StartsWith($modulePrefix) })) {", build)
        self.assertNotIn("Get-ChildItem $modulesDir -Filter '*.ps1'", build)
        self.assertIn(r'dst = "modules\$name"', build)

    def test_orchestrator_refuses_a_module_missing_from_package(self):
        text = self.ORCHESTRATOR.read_text(encoding="utf-8-sig")
        self.assertIn('Fail-BeforeStart "модуль не найден: $mod"', text)


class TestPreconditionRefusalsBeforeFirstStep(unittest.TestCase):
    """Отказы предусловий оркестратора случаются до шагов и до регистрации откатов.

    Шаг 19 плана, критерий «ни один сценарий не приводит к полусобранному состоянию
    без отката»: отказ предусловия обязан происходить тогда, когда откатывать ещё
    нечего, иначе отказ сам создаёт полусобранное состояние.
    """

    ORCHESTRATOR = ROOT / "installer" / "fok" / "install-fok.ps1"

    def text(self) -> str:
        return self.ORCHESTRATOR.read_text(encoding="utf-8-sig")

    def test_config_validator_refusal_precedes_the_module_loop(self):
        t = self.text()
        self.assertLess(
            t.index("валидатор конфигурации не найден"),
            t.index("foreach ($mod in $modules)"),
            "отказ по валидатору конфигурации стоит после начала шагов",
        )

    def test_manifest_refusal_precedes_the_module_loop(self):
        t = self.text()
        self.assertLess(
            t.index("манифест не найден"),
            t.index("foreach ($mod in $modules)"),
            "отказ по манифесту стоит после начала шагов",
        )

    def test_orchestrator_registers_no_rollback_itself(self):
        self.assertNotIn(
            "Register-PerplRollback",
            self.text(),
            "откаты регистрируют модули, оркестратор не регистрирует ничего",
        )

    def test_fail_before_start_records_preconditions_and_does_not_roll_back(self):
        body = self.text().split("function Fail-BeforeStart {", 1)[1].split("\n}", 1)[0]
        self.assertIn("Write-PerplJournal -Event fail -Step 'preconditions'", body)
        self.assertIn("throw $Reason", body)
        self.assertNotIn("Invoke-PerplRollbackAll", body, "отказ предусловия не запускает откат")

    def test_module_existence_is_checked_before_that_module_runs(self):
        t = self.text()
        self.assertLess(
            t.index('Fail-BeforeStart "модуль не найден: $mod"'),
            t.index(". $path"),
            "модуль запускается раньше проверки своего наличия",
        )


def orchestrator_module_list() -> list[str]:
    """Имена модулей из списка оркестратора, в порядке исполнения."""
    lines = (ROOT / "installer" / "fok" / "install-fok.ps1").read_text(encoding="utf-8-sig").splitlines()
    start = [i for i, line in enumerate(lines) if "$modules = @(" in line][0]
    block = []
    for line in lines[start + 1:]:
        if line.strip() == ")":
            break
        block.append(line)
    return re.findall(r"'modules\\([^']+)'", "\n".join(block))


class TestModulePreflightRefusalLive(unittest.TestCase):
    """Живой прогон оркестратора на временном пакете с подставными модулями.

    Шаг 19 плана, сценарий «отсутствие компонентов пакета». До правки отсутствие
    модуля в середине списка давало полусобранное состояние без отката: живой
    прогон 30.12.2026 на пакете без modules\\03-node.ps1 дал start и ok для трёх
    первых модулей, три созданных файла на месте, затем fail preconditions и ни
    одной записи rollback. После правки отказ приходит до первого шага.

    Пакет временный: оркестратор, common.psm1 и валидатор берутся из репозитория,
    конфигурация и манифест — минимальные, модули — подставные, они только пишут
    файл-свидетель и регистрируют его удаление как откат. Проверяются обе стороны:
    пакет без модуля (отказ до шагов) и полный пакет (установка доходит до конца).
    """

    INSTALLER = ROOT / "installer" / "fok"

    STUB = """# probe stub module {ident}
Invoke-PerplStep -Name 'stub-{ident}' -Body {{
    $m = Join-Path $env:PROBE_DIR 'made-{ident}.txt'
    [System.IO.File]::WriteAllText($m, 'made by {ident}')
    Register-PerplRollback -Undo {{ param($p) Remove-Item -LiteralPath $p -Force -ErrorAction SilentlyContinue }} -UndoArgs @($m)
    return @{{ made = $m }}
}}
"""

    def build_package(self, tmp: Path, missing: str | None, root: Path) -> Path:
        """Собирает временный пакет установщика под переданный корень установки."""
        pkg = tmp / "pkg"
        for name in ("install-fok.ps1", "common.psm1", "config-validate.ps1"):
            (pkg).mkdir(parents=True, exist_ok=True)
            (pkg / name).write_bytes((self.INSTALLER / name).read_bytes())
        (pkg / "config").mkdir(parents=True, exist_ok=True)
        # Целевая конфигурация фиксирует корень установки, а оркестратор отказывает
        # при расхождении с ним. Зашитый C:\Perpl_onprem делал живой прогон
        # непереносимым, поэтому корень временный и копия конфигурации говорит то же.
        cfg = json.loads((ROOT / "config" / "example.json").read_text(encoding="utf-8-sig"))
        cfg["install_root"] = str(root)
        for name in ("schema.json", "example.json"):
            if name == "example.json":
                data = json.dumps(cfg, ensure_ascii=False, indent=2).encode("utf-8")
            else:
                data = (ROOT / "config" / name).read_bytes()
            (pkg / "config" / name).write_bytes(data)
            if os.name != "nt":
                # Оркестратор собирает путь как config\\schema.json: на Windows это тот
                # же файл, на POSIX обратный слэш — часть имени. Кладём копию с таким
                # именем, чтобы прогон шёл по той же ветке кода, что и на FOK.
                (pkg / ("config\\" + name)).write_bytes(data)
        (pkg / "releases").mkdir(parents=True, exist_ok=True)
        (pkg / "releases" / "manifest.json").write_text(
            json.dumps({"manifest_version": 1, "created": "2026-12-30", "description": "probe stub", "entries": {}}),
            encoding="utf-8",
        )
        (pkg / "modules").mkdir(parents=True, exist_ok=True)
        for name in orchestrator_module_list():
            if name == missing:
                continue
            ident = re.sub(r"[^0-9a-z]+", "-", Path(name).stem).strip("-")
            (pkg / "modules" / name).write_text(self.STUB.format(ident=ident), encoding="ascii")
        return pkg

    def run_installer(self, missing: str | None = None) -> tuple[list[dict], list[str]]:
        """Запускает оркестратор на временном пакете; возвращает журнал и файлы-свидетели."""
        import subprocess
        import tempfile

        pwsh = _pwsh()
        if pwsh is None:
            self.skipTest("pwsh недоступен: живой прогон оркестратора не проверяется")
        tmp = Path(tempfile.mkdtemp(prefix="perpl-preflight-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(tmp, ignore_errors=True))
        root = tmp / "root"
        secrets_dir = root / "state" / "secrets"
        secrets_dir.mkdir(parents=True)
        secret_file = secrets_dir / "MCP_BEARER.bin"
        if os.name == "nt":
            # На Windows хранилище читается по-настоящему, поэтому и фикстура честная:
            # блоб шифруется DPAPI CurrentUser тем же pwsh и той же учёткой.
            seal = (
                "$p = [System.Security.Cryptography.ProtectedData]::Protect("
                "[System.Text.Encoding]::UTF8.GetBytes('probe'), $null, "
                "[System.Security.Cryptography.DataProtectionScope]::CurrentUser); "
                "[System.IO.File]::WriteAllText('" + str(secret_file) + "', [Convert]::ToBase64String($p))"
            )
            sealed = subprocess.run(
                [pwsh, "-NoProfile", "-Command", seal],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
                check=False,
            )
            if sealed.returncode != 0:
                self.skipTest("DPAPI-блоб секрета не создан: " + (sealed.stderr or "").strip())
        else:
            # На POSIX DPAPI физически нет: проверяется наличие, не содержимое.
            secret_file.write_text("AAAA", encoding="ascii")
        # Пункт 13 аудита 30.12.2026: предусловие проверяет все три ключа до
        # первого шага, поэтому временное хранилище получает и их. Иначе живой
        # прогон останавливался бы отказом раньше проверяемого сценария.
        for extra in ("DEEPSEEK_API_KEY", "NGROK_AUTHTOKEN"):
            extra_file = secrets_dir / (extra + ".bin")
            if os.name == "nt":
                seal_extra = (
                    "$p = [System.Security.Cryptography.ProtectedData]::Protect("
                    "[System.Text.Encoding]::UTF8.GetBytes('probe'), $null, "
                    "[System.Security.Cryptography.DataProtectionScope]::CurrentUser); "
                    "[System.IO.File]::WriteAllText('" + str(extra_file) + "', [Convert]::ToBase64String($p))"
                )
                sealed_extra = subprocess.run(
                    [pwsh, "-NoProfile", "-Command", seal_extra],
                    capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, check=False,
                )
                if sealed_extra.returncode != 0:
                    self.skipTest("DPAPI-блоб секрета не создан: " + (sealed_extra.stderr or "").strip())
            else:
                extra_file.write_text("AAAA", encoding="ascii")
        pkg = self.build_package(tmp, missing, root)
        journal_dir = tmp / "state"
        made = tmp / "made"
        made.mkdir()
        script = (
            "function global:Get-NetTCPConnection { param([int]$LocalPort,[string]$State) return @() }\n"
            f". '{pkg / 'install-fok.ps1'}' -Root '{root}' -JournalDir '{journal_dir}' "
            f"-ConfigPath '{pkg / 'config' / 'example.json'}'\n"
        )
        env = dict(os.environ)
        env["PROBE_DIR"] = str(made)
        subprocess.run(
            [pwsh, "-NoProfile", "-Command", script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=180,
            check=False,
            env=env,
        )
        journal_path = journal_dir / "install-journal.jsonl"
        events = []
        if journal_path.exists():
            for line in journal_path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    events.append(json.loads(line))
        return events, sorted(p.name for p in made.iterdir())

    def test_missing_module_refuses_before_any_step_and_leaves_nothing(self):
        events, made = self.run_installer(missing="03-node.ps1")
        fails = [e for e in events if e["event"] == "fail"]
        self.assertEqual(len(fails), 1, f"ожидался один отказ, журнал: {events}")
        self.assertEqual(fails[0]["step"], "preconditions", "отказ обязан быть предусловием")
        self.assertIn("модули не найдены", fails[0]["data"]["error"])
        self.assertIn("modules\\03-node.ps1", fails[0]["data"]["error"])
        steps = [e for e in events if str(e["step"]).startswith("stub-")]
        self.assertEqual(steps, [], "до отказа не должен отработать ни один модуль")
        self.assertEqual(made, [], "отказ предусловия не должен оставлять созданных файлов")

    def test_full_package_installs_to_the_end(self):
        events, made = self.run_installer(missing=None)
        self.assertEqual([e for e in events if e["event"] == "fail"], [], "полный пакет не должен падать")
        self.assertEqual(events[-1]["event"], "ok")
        self.assertEqual(events[-1]["step"], "install-fok.complete", "установка не дошла до конца")
        self.assertEqual(len(made), len(orchestrator_module_list()), "отработали не все модули")


UNINSTALL = ROOT / "installer" / "fok" / "uninstall-fok.ps1"


def uninstall_text() -> str:
    return UNINSTALL.read_text(encoding="utf-8-sig")


def uninstall_dirs() -> list[str]:
    """Пути из фиксированного списка удаления, в порядке файла."""
    lines = uninstall_text().splitlines()
    start = [i for i, line in enumerate(lines) if "$dirs = @(" in line][0]
    block = []
    for line in lines[start + 1:]:
        if line.strip() == ")":
            break
        if line.strip().startswith("#"):
            continue
        block.append(line)
    return re.findall(r"'([^']+)'", "\n".join(block))


def module_root_paths() -> set[str]:
    """Пути под корнем установки, которые модули собирают литералом.

    Второй аргумент Join-Path в части модулей — переменная, такие пути сюда не
    попадают: множество ниже — нижняя граница, а не полный перечень.
    """
    pattern = re.compile(r"Join-Path\s+(\$root|\$script:Root|\$Root)\s+'([^']+)'")
    found: set[str] = set()
    for path in sorted(MODULES.glob("*.ps1")):
        text = path.read_text(encoding="utf-8-sig")
        for match in pattern.finditer(text):
            rel = match.group(2).replace("\\\\", "\\")
            parts = rel.split("\\")
            key = "\\".join(parts[:2]) if parts[0] in ("releases", "state") and len(parts) > 1 else parts[0]
            found.add(key)
    return found


class TestUninstallCoversInstallerFootprint(unittest.TestCase):
    """Список удаления покрывает то, что создаёт установщик.

    Разбор шага 20 показал расхождение: удаление снимало тринадцать путей окна
    8.1, а установщик создаёт больше, поэтому второй цикл видел остатки первого
    (база хранилища, блобы DPAPI, профиль узла, собранные venv). Решение
    архитектора 30.12.2026: снимать всё созданное, кроме замороженных владельцем
    config\\ngrok-policy.yml и ngrok\\ngrok.exe.
    """

    ADDED = [
        "releases\\as-server-src", "releases\\as-venv", "releases\\mcp-proxy-venv",
        "releases\\opencode", "releases\\opencode-mcp", "releases\\pgsql",
        "state\\secrets", "state\\pgsql-data", "state\\perpl-profil-uzla.json",
        "state\\backups", "state\\ascli",
        "logs", "requirements",
    ]

    def test_list_has_twenty_six_paths_and_the_twelve_added(self):
        # Правка класса (i) по слову архитектора 30.12.2026: снятие установки
        # убирает и prefect.yaml из корня, потому что его кладёт шаг каталога, а
        # не оператор. Путей стало двадцать пять; смысл проверки не изменился —
        # список по-прежнему обязан содержать всё, что создаёт установщик.
        # D82 добавила state\backups: каталог копий базы хранилища создаёт шаг
        # 07, значит снятие обязано его убирать. D92 добавила state\ascli:
        # рабочий каталог потоков хранилища тоже создаёт шаг 07. Путей двадцать
        # семь.
        dirs = uninstall_dirs()
        self.assertEqual(len(dirs), 27, dirs)
        for rel in self.ADDED:
            self.assertIn(rel, dirs)
        self.assertIn("prefect.yaml", dirs)

    def test_every_literal_module_path_is_covered(self):
        frozen_or_parent = {"ngrok", "config", "releases", "state"}
        uncovered = module_root_paths() - frozen_or_parent - set(uninstall_dirs())
        self.assertEqual(uncovered, set(), f"не покрыто удалением: {sorted(uncovered)}")

    def test_frozen_positions_are_not_removed(self):
        dirs = uninstall_dirs()
        self.assertNotIn("config", dirs)
        self.assertNotIn("ngrok", dirs)
        self.assertIn("config\\ngrok-policy.yml", uninstall_text())

    def test_journal_is_read_before_state_install_is_deleted(self):
        text = uninstall_text()
        self.assertLess(text.index("$accountsOk = $false"), text.index("$dirs = @("))
        self.assertLess(text.index("$accountsOk = $false"), text.index("Remove-Item $p -Recurse"))

    def test_removal_failure_is_not_silent(self):
        self.assertIn("Remove-Item $p -Recurse -Force -ErrorAction Stop", uninstall_text())
        self.assertIn('Write-Warning "каталог ${rel}: $($_.Exception.Message)"', uninstall_text())

    def test_clean_message_follows_the_checks(self):
        text = uninstall_text()
        message_at = text.index("Write-Host ('Откат завершён'")
        for marker in ("$dirsLeft = @()", "$accountsLeft = @()", "$problems.Count -gt 0) { $exitCode = 2 }"):
            self.assertLess(text.index(marker), message_at, marker)


class TestUninstallCleanlinessLive(unittest.TestCase):
    """Живой прогон удаления на временном корне: остатки ловятся, чистый итог правдив.

    До правки удаление проверяло только службы, корень и ngrok.exe, а сообщение
    печатало до проверки: прогон 30.12.2026 на временном корне оставлял каталоги
    на диске и всё равно печатал «Откат завершён чисто» с кодом 0. После правки
    тот же прогон с подменой Remove-Item на пустышку даёт предупреждение о
    каталогах, dirs_left и код 2, а прогон с настоящим удалением — код 0 и
    отсутствие каталогов на диске.

    Пути с обратным слэшем (releases\\..., state\\...) на POSIX не разрешаются,
    поэтому живьём здесь проверяются каталоги без слэша (catalog, logs); покрытие
    остальных путей проверяет статический тест выше. Подмены: Get-Service,
    Get-LocalUser, Remove-LocalUser и при нужде Remove-Item — на Linux этих
    командлетов нет, без подмен скрипт до проверки чистоты не доходит.
    """

    HARNESS = """param([string]$Script,[string]$Root,[string]$JournalDir,[switch]$NoRemove,[switch]$ServiceLeft,[switch]$AccountLeft,[switch]$ForceAccounts,[switch]$WithTasks)
function global:Get-Service { param([string]$Name, $ErrorAction)
    if ($ServiceLeft) { return [pscustomobject]@{ Name = $(if ($Name) { $Name } else { 'perpl-engine' }); Status = 'Stopped' } }
    return $(if ($Name) { $null } else { @() }) }
function global:Get-LocalUser { param([string]$Name, $ErrorAction)
    if ($AccountLeft -and $Name) { return [pscustomobject]@{ Name = $Name } }
    return $null }
function global:Remove-LocalUser { param([string]$Name) }
$global:Removed = @()
$global:FakeTasks = @()
if ($WithTasks) { $global:FakeTasks = @('PerplInitdb', 'perpl-window-restore', 'perpl-window-tunnel', 'perpl-tunnel-mgmt-temp') }
function global:Get-ScheduledTask { param([string]$TaskName, $ErrorAction)
    if (-not $WithTasks) { return $null }
    if ($TaskName.Contains('*')) { return @($global:FakeTasks | Where-Object { $_ -like $TaskName } | ForEach-Object { [pscustomobject]@{ TaskName = $_ } }) }
    if ($global:FakeTasks -contains $TaskName) { return [pscustomobject]@{ TaskName = $TaskName } }
    return $null }
function global:Unregister-ScheduledTask { param([string]$TaskName, [switch]$Confirm, $ErrorAction)
    $global:Removed += $TaskName
    $global:FakeTasks = @($global:FakeTasks | Where-Object { $_ -ne $TaskName }) }
$global:RemoveCalls = 0
if ($NoRemove) { function global:Remove-Item { param($Path, [switch]$Recurse, [switch]$Force, $ErrorAction) $global:RemoveCalls++ } }
$p = @{ Root = $Root; JournalDir = $JournalDir }
if ($ForceAccounts) { $p['ForceAccounts'] = $true }
$out = & $Script @p *>&1
$out | ForEach-Object { $_.ToString() }
"REMOVECALLS=$global:RemoveCalls"
"TASKS_REMOVED=$($global:Removed -join ',')"
"TASKS_LEFT=$($global:FakeTasks -join ',')"
"EXIT=$LASTEXITCODE"
"""

    def run_uninstall(self, **flags) -> tuple[str, Path]:
        import subprocess
        import tempfile

        pwsh = _pwsh()
        if pwsh is None:
            self.skipTest("pwsh недоступен: живой прогон удаления не проверяется")
        tmp = Path(tempfile.mkdtemp(prefix="perpl-uninstall-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(tmp, ignore_errors=True))
        root = tmp / "root"
        root.mkdir()
        for name in ("catalog", "logs"):
            (root / name).mkdir()
        journal_dir = tmp / "state"
        journal_dir.mkdir()
        (journal_dir / "install-journal.jsonl").write_text(
            '{"step":"accounts","event":"ok"}\n', encoding="utf-8"
        )
        harness = tmp / "harness.ps1"
        harness.write_text(self.HARNESS, encoding="ascii")
        argv = [pwsh, "-NoProfile", "-File", str(harness), "-Script", str(UNINSTALL),
                "-Root", str(root), "-JournalDir", str(journal_dir)]
        for name, value in flags.items():
            if value:
                argv.append("-" + name)
        proc = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
        return proc.stdout + proc.stderr, root

    def test_real_removal_reaches_a_true_clean_state(self):
        out, root = self.run_uninstall()
        self.assertIn("EXIT=0", out, out)
        self.assertIn("Откат завершён чисто", out)
        self.assertIn("dirs_left=0", out)
        self.assertFalse((root / "catalog").exists())
        self.assertFalse((root / "logs").exists())

    def test_leftovers_are_reported_and_change_the_exit_code(self):
        out, root = self.run_uninstall(NoRemove=True)
        self.assertIn("EXIT=2", out, out)
        self.assertIn("каталоги остались: catalog, logs", out)
        self.assertIn("dirs_left=2", out)
        self.assertIn("с замечаниями", out)
        self.assertNotIn("Откат завершён чисто", out)
        self.assertTrue((root / "logs").exists())

    def test_leftover_service_is_reported(self):
        out, _ = self.run_uninstall(ServiceLeft=True)
        self.assertIn("EXIT=2", out, out)
        self.assertIn("службы остались: perpl-engine", out)
        self.assertIn("services_left=1", out)

    def test_leftover_account_is_reported(self):
        out, _ = self.run_uninstall(AccountLeft=True, ForceAccounts=True)
        self.assertIn("EXIT=2", out, out)
        self.assertIn("учётки остались: perpl_eng, perpl_svc, pplx_svc", out)
        self.assertIn("accounts_left=3", out)

    def test_only_installer_task_is_unregistered(self):
        # Блокер 2 P4E (31.12.2026): маска 'Perpl*' снимала задачи окна
        # (perpl-window-restore, perpl-window-tunnel и остальные) и резерв
        # владельца perpl-tunnel-mgmt-temp, то есть страховку канала — ровно в
        # тот момент, когда канал снимают и она нужна.
        out, _ = self.run_uninstall(WithTasks=True)
        self.assertIn("EXIT=0", out, out)
        self.assertIn("TASKS_REMOVED=PerplInitdb", out)
        left = out.split("TASKS_LEFT=")[1].split("\n")[0]
        for name in ("perpl-window-restore", "perpl-window-tunnel", "perpl-tunnel-mgmt-temp"):
            self.assertIn(name, left)
        # Задача окна остатком установки не считается: иначе снятие вечно
        # отвечает кодом 2 на чужой страховке.
        self.assertIn("tasks_left=0", out)

    def test_task_removal_uses_the_exact_name_not_the_mask(self):
        t = UNINSTALL.read_text(encoding="utf-8-sig")
        self.assertIn("$installerTasks = @('PerplInitdb')", t)
        self.assertNotIn("Get-ScheduledTask -TaskName 'Perpl*'", t)
        # Снятие и проверка остатков считают по одному и тому же списку.
        self.assertEqual(t.count("foreach ($tn in $installerTasks)"), 2)


class TestUninstallSecondPassLive(unittest.TestCase):
    """Двухпроходное снятие: занятость на первом проходе, код 0 на повторе.

    Первый проход упирается в занятый файл: на Windows занятость внутри
    state\\install обнаруживается переименованием каталога целиком, поэтому
    подмена роняет Rename-Item. Журнал обязан остаться на месте — без него
    повторное снятие отказывает «журнал установки не найден». Занятость снята:
    второй проход по тому же корню обязан дойти до кода 0 и убрать и журнал, и
    каталог. До этой проверки второй проход не проверял ни один тест (D97, D100).

    Пути с обратным слэшем на POSIX разрешаются как обычные каталоги, поэтому
    журнал кладётся в state/install того же корня, что указан сценарию.
    """

    HARNESS = """param([string]$Script,[string]$Root,[string]$JournalDir,[switch]$LockedRename)
function global:Get-Service { param([string]$Name, $ErrorAction)
    return $(if ($Name) { $null } else { @() }) }
function global:Get-LocalUser { param([string]$Name, $ErrorAction) return $null }
function global:Remove-LocalUser { param([string]$Name) }
function global:Get-ScheduledTask { param([string]$TaskName, $ErrorAction) return $null }
function global:Unregister-ScheduledTask { param([string]$TaskName, [switch]$Confirm, $ErrorAction) }
if ($LockedRename) {
    function global:Rename-Item {
        [CmdletBinding()]
        param([Parameter(Mandatory=$true)][string]$LiteralPath, [string]$NewName)
        throw [System.IO.IOException]::new('the file is locked by another process')
    }
}
$out = & $Script -Root $Root -JournalDir $JournalDir *>&1
$out | ForEach-Object { $_.ToString() }
"EXIT=$LASTEXITCODE"
"""

    def prepare(self) -> tuple[Path, Path, Path]:
        import tempfile

        tmp = Path(tempfile.mkdtemp(prefix="perpl-uninstall-twopass-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(tmp, ignore_errors=True))
        root = tmp / "root"
        root.mkdir()
        for name in ("catalog", "logs"):
            (root / name).mkdir()
        journal_dir = root / "state" / "install"
        journal_dir.mkdir(parents=True)
        journal = journal_dir / "install-journal.jsonl"
        journal.write_text('{"step":"accounts","event":"ok"}\n', encoding="utf-8")
        harness = tmp / "harness.ps1"
        harness.write_text(self.HARNESS, encoding="ascii")
        return root, journal, harness

    def run_pass(self, root: Path, harness: Path, locked: bool) -> str:
        import subprocess

        pwsh = _pwsh()
        if pwsh is None:
            self.skipTest("pwsh недоступен: двухпроходное снятие не проверяется живьём")
        argv = [pwsh, "-NoProfile", "-File", str(harness), "-Script", str(UNINSTALL),
                "-Root", str(root), "-JournalDir", str(root / "state" / "install")]
        if locked:
            argv.append("-LockedRename")
        proc = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=180)
        return proc.stdout + proc.stderr

    def test_a_locked_journal_on_the_first_pass_lets_the_second_pass_reach_code_zero(self):
        root, journal, harness = self.prepare()
        first = self.run_pass(root, harness, locked=True)
        kept = journal.exists()
        content = journal.read_text(encoding="utf-8") if kept else ""
        second = self.run_pass(root, harness, locked=False)
        self.assertIn("EXIT=2", first, "первый проход не ответил кодом 2: " + first[-800:])
        self.assertTrue(kept, "журнал исчез на первом проходе: повторное снятие откажет. "
                        + first[-800:] + " | второй проход: " + second[-800:])
        self.assertIn('{"step":"accounts","event":"ok"}', content,
                      "содержимое журнала изменилось на первом проходе: " + content[:400])
        self.assertIn("EXIT=0", second, "повтор после снятия занятости не дошёл до кода 0: "
                      + second[-800:])
        self.assertIn("Откат завершён чисто", second, second[-800:])
        self.assertFalse(journal.exists(), "журнал остался после чистого повтора: " + second[-800:])
        self.assertFalse((root / "state" / "install").exists(),
                         "каталог state\\install остался после чистого повтора")
        self.assertFalse((root / "state" / "install~").exists(),
                         "соседний каталог state\\install~ остался после чистого повтора")


class TestBootstrapExitCode(unittest.TestCase):
    """Находка аудита Р2: загрузчик терял код выхода установщика.

    До правки bootstrap-fok.ps1 сообщал exit 0 при провале установки: объект
    процесса не удерживал дескриптор, .ExitCode после WaitForExit отдавал
    пустое значение, а exit $null в PowerShell — это код 0. Проверяются обе
    стороны: исходник загрузчика делает ровно то, что нужно, и сама связка
    Start-Process + WaitForExit на этой платформе отдаёт код ребёнка, а не пусто.
    """

    BOOTSTRAP = ROOT / "installer" / "fok" / "bootstrap-fok.ps1"

    HARNESS = """$exe = (Get-Process -Id $PID).Path
$p = Start-Process -FilePath $exe -ArgumentList @('-NoProfile','-File','__CHILD__') -PassThru -NoNewWindow
$null = $p.Handle
if (-not $p.WaitForExit(120000)) { throw 'ребёнок не завершился' }
if ($null -eq $p.ExitCode) { Write-Host 'EXIT=EMPTY'; exit 3 }
Write-Host ('EXIT=' + $p.ExitCode)
exit 0
"""

    def test_handle_is_taken_before_wait_and_empty_code_is_a_failure(self):
        t = self.BOOTSTRAP.read_text(encoding="utf-8-sig")
        start = t.index("$p = Start-Process")
        handle = t.index("$null = $p.Handle")
        wait = t.index("$p.WaitForExit(7200000)")
        self.assertLess(start, handle, "дескриптор не удерживается сразу после запуска")
        self.assertLess(handle, wait, "дескриптор берётся после ожидания: ExitCode будет пуст")
        self.assertIn("$exitCode = 1", t, "у загрузчика нет отказного кода по умолчанию")
        self.assertLess(
            t.index("$null -eq $p.ExitCode"),
            t.index("$exitCode = $p.ExitCode"),
            "пустой код выхода попадает в exit без проверки",
        )

    def test_child_exit_code_survives_the_wait(self):
        import subprocess
        import tempfile

        pwsh = _pwsh()
        if pwsh is None:
            self.skipTest("pwsh недоступен: живая проверка кода выхода не идёт")
        tmp = Path(tempfile.mkdtemp(prefix="perpl-exitcode-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(tmp, ignore_errors=True))
        child = tmp / "child.ps1"
        child.write_text("exit 7\n", encoding="ascii")
        harness = tmp / "harness.ps1"
        harness.write_text(self.HARNESS.replace("__CHILD__", str(child)), encoding="utf-8")
        proc = subprocess.run(
            [pwsh, "-NoProfile", "-File", str(harness)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180,
        )
        out = proc.stdout + proc.stderr
        self.assertIn("EXIT=7", out, out)


class TestUninstallProfileHonesty(unittest.TestCase):
    """Находка аудита Р3: снятие отвечало «чисто» при живой учётке и профиле.

    До правки ветка pplx_svc при существующем профиле и без -ForceAccounts делала
    continue, учётка не попадала в $accountsRemoved, проверка чистоты её не видела,
    и обычное снятие печатало «Откат завершён чисто» с кодом 0 при оставшейся
    учётке. Профили C:\\Users\\perpl_eng, perpl_svc и pplx_svc не удалялись и с
    -ForceAccounts: Remove-LocalUser профиль не трогает, а каталог остаётся за
    удалённым SID, из-за чего второй цикл установки получает отказ в доступе или
    суффиксное имя C:\\Users\\pplx_svc.<СУФФИКС>.
    """

    def test_skipped_account_is_intentional_and_not_a_problem(self):
        """Решение 30.12.2026: остаток pplx_svc без -ForceAccounts намеренный.

        Раньше пропуск шёл в problems и код 2 был неизбежен; теперь остаток
        объявляется отдельной строкой вывода, а в проверку чистоты не попадает.
        """
        t = uninstall_text()
        self.assertIn("$accountsIntentional += $n", t)
        self.assertIn("оставлено намеренно (pplx_svc, для удаления -ForceAccounts)", t)
        self.assertNotIn("учётки оставлены без -ForceAccounts: ", t)

    def test_profile_is_removed_with_the_account_and_via_the_profile_entry(self):
        t = uninstall_text()
        self.assertIn("function Remove-PerplUserProfile", t)
        self.assertIn("Win32_UserProfile", t)
        self.assertIn("Remove-CimInstance -InputObject $item -ErrorAction Stop", t)
        self.assertNotIn("if ($ForceAccounts) { Remove-PerplUserProfile -Name $n }", t)
        # Дефект D9: профиль ищется по SID из ProfileList, и SID передаётся до удаления
        # учётки — после Remove-LocalUser имя не разрешается.
        self.assertIn("\n            Remove-PerplUserProfile -Name $n -Sid $svcSid\n", t)
        self.assertLess(
            t.index("function Remove-PerplUserProfile"),
            t.index("\n            Remove-PerplUserProfile -Name $n -Sid $svcSid\n"),
            "функция снятия профиля объявлена после её вызова",
        )

    def test_remaining_profile_changes_the_exit_code(self):
        t = uninstall_text()
        self.assertIn("профили остались: ", t)
        self.assertIn("Write-Host ('profiles_left=' + $profilesLeft.Count)", t)
        self.assertLess(
            t.index("if ($profilesLeft.Count -gt 0) { $problems += "),
            t.index("Write-Host ('Откат завершён'"),
            "профили проверяются после печати итога",
        )
        self.assertLess(
            t.index("if ($profilesLeft.Count -gt 0) { $problems += "),
            t.index("if ($problems.Count -gt 0) { $exitCode = 2 }"),
            "остаток профиля не поднимает код возврата",
        )


class TestPackageProvenance(unittest.TestCase):
    """Находка аудита Н6: пакет, который скачивает загрузчик, не соответствовал HEAD.

    ZIP собирался из рабочего каталога, состав брался обходом каталогов, и в dist
    лежал пакет от 29.12 против HEAD: оркестратор без предполётного прохода и
    снятие без проверки чистоты. Ворота CI собирали свой ZIP и расхождение с
    закоммиченным не ловили. Здесь закреплены три части правки: состав по
    git ls-files, запрет сборки из грязного дерева с полями source_commit и
    worktree_clean, и ворота ZIP=HEAD по парам src→dst из описи files.json.
    """

    BUILDER = ROOT / "tools" / "build-fok-package.ps1"
    WORKFLOW = ROOT / ".github" / "workflows" / "build-fok-package.yml"

    def builder_text(self):
        return self.BUILDER.read_text(encoding="utf-8-sig")

    def test_composition_comes_from_the_git_index(self):
        t = self.builder_text()
        self.assertIn("Invoke-PerplGit @('ls-files')", t)
        for prefix in ("installer/fok/modules/", "requirements/", "catalog/", "bin/"):
            self.assertIn(prefix, t, prefix)
        self.assertNotIn("Get-ChildItem $modulesDir -Filter '*.ps1'", t)
        self.assertNotIn("Get-ChildItem (Join-Path $RepoRoot 'catalog')", t)
        self.assertNotIn("Get-ChildItem $reqDir -Recurse -File", t)
        self.assertIn("if ($trackedFiles -notcontains $gitPath)", t)

    def test_builder_refuses_a_dirty_tree_and_records_provenance(self):
        t = self.builder_text()
        self.assertIn("Invoke-PerplGit @('status', '--porcelain')", t)
        self.assertIn("сборка из грязного дерева запрещена", t)
        self.assertIn("$sourceCommit = @(Invoke-PerplGit @('rev-parse', 'HEAD'))[0]", t)
        self.assertIn("source_commit = $sourceCommit", t)
        self.assertIn("worktree_clean = $true", t)
        self.assertIn(
            "$pkgInv | ConvertTo-Json -Depth 4 | Set-Content -Path (Join-Path $staging 'files.json')",
            t,
        )
        bs = chr(92) * 2
        self.assertIn("src = ($it.src -replace '" + bs + "', '/')", t)

    def test_build_outputs_do_not_count_as_a_dirty_tree(self):
        # Живой отказ 30.12 в CI: проверка воспроизводимости собирает пакет
        # дважды в одном дереве, и второй запуск упирался в замок и ZIP первой
        # сборки. Каталог dist — вывод сборки, а не правка исходников, поэтому
        # из проверки чистоты он исключён; всё остальное по-прежнему обязано
        # совпадать с HEAD.
        t = self.builder_text()
        self.assertIn("$sourceDirty = @($dirtyLines | Where-Object {", t)
        bs = chr(92) * 2
        self.assertIn("($p -replace '" + bs + "', '/') -notlike 'dist/*'", t)
        self.assertIn("($sourceDirty -join '; ')", t)

    def test_gate_compares_every_shipped_file_with_head(self):
        t = self.WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("- name: Prove the package matches HEAD file by file", t)
        self.assertIn("git hash-object -- $local", t)
        self.assertIn('"HEAD:" + $f.src', t)
        gate = t.index("Prove the package matches HEAD file by file")
        self.assertLess(t.index("Build package from synthesized inputs"), gate)
        self.assertLess(gate, t.index("Prove the package is byte-reproducible"))
        for need in ("installer/fok/install-fok.ps1", "installer/fok/uninstall-fok.ps1", "tools/stamp-lines.js"):
            self.assertIn(need, t[gate:], need)

    def test_package_is_uploaded_as_a_run_artifact(self):
        # Шаг 23: указатель ревью-пакета должен вести на скачиваемый ZIP, а не
        # только на строку журнала. Выгрузка стоит после доказательства
        # воспроизводимости и берёт ровно тот пакет, который назван в
        # bundle.lock.json: иначе в артефакт могли бы попасть две сборки.
        t = self.WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("actions/upload-artifact@v4", t)
        self.assertIn("name: fok-installer-package", t)
        self.assertIn("if-no-files-found: error", t)
        self.assertIn("$lock.bundle_file", t)
        stage = t.index("Stage package artifact")
        self.assertLess(t.index("Prove the package is byte-reproducible"), stage)
        self.assertLess(stage, t.index("Upload package artifact"))


class TestBridgeSecretPrecondition(unittest.TestCase):
    """Находка аудита Н8: секрет моста MCP_BEARER на чистом узле никто не создаёт.

    11-tunnel.ps1 останавливает шаг, если секрета моста нет в хранилище, а
    загрузчик передаёт только GITHUB_TOKEN_DEV, DEEPSEEK_API_KEY и
    NGROK_AUTHTOKEN. Предусловия этого не проверяли, поэтому установка доходила
    до шага туннеля, падала и откатывала всё сделанное, хотя от владельца нужно
    было одно действие до старта. Хранилище — DPAPI CurrentUser, поэтому секрет
    вносится под той же учёткой, из-под которой идёт установка. Здесь закреплено:
    проверка стоит в предусловиях до первого шага, а сообщение различает
    «секрета нет» и «секрет не читается под текущей учёткой».
    """

    COMMON = ROOT / "installer" / "fok" / "common.psm1"
    INSTALLER = ROOT / "installer" / "fok" / "install-fok.ps1"

    def installer_text(self) -> str:
        return self.INSTALLER.read_text(encoding="utf-8-sig")

    def common_text(self) -> str:
        return self.COMMON.read_text(encoding="utf-8-sig")

    def test_secret_is_checked_before_the_first_step(self):
        t = self.installer_text()
        self.assertIn("$bridgeTokenName = [string]$cfg.secrets.bridge_token", t)
        self.assertIn("Assert-PerplSecretReadable -Root $Root -Name $bridgeTokenName", t)
        check = t.index("Assert-PerplSecretReadable -Root $Root -Name $bridgeTokenName")
        self.assertLess(check, t.index("$modules = @("), "проверка секрета обязана идти до шагов")
        self.assertLess(check, t.index("foreach ($mod in $modules)"))

    def test_store_reader_distinguishes_missing_and_foreign_account(self):
        t = self.common_text()
        self.assertIn("function Assert-PerplSecretReadable {", t)
        self.assertIn("Assert-PerplSecretReadable", t.split("Export-ModuleMember", 1)[1])
        self.assertIn("[System.IO.Path]::Combine($Root, 'state', 'secrets', $Name + '.bin')", t)
        self.assertIn("DataProtectionScope]::CurrentUser", t)
        self.assertIn("отсутствует в хранилище узла", t)
        self.assertIn("не читается под текущей учёткой", t)
        # Пункт 6 аудита 30.12.2026: сообщение не ссылается на файл, которого в
        # пакете нет, и называет рабочую переменную.
        self.assertIn("Задайте машинную переменную " + '" + $Name + "' + "", t)
        self.assertNotIn("installer/secrets.py", t)

    def test_platform_without_dpapi_is_written_to_the_journal(self):
        """Невозможность проверки читаемости обязана быть видна в журнале.

        Иначе платформенная ветка станет молчаливым пропуском: установка пойдёт
        дальше, а следов того, что секрет не проверялся, не останется.
        """
        import subprocess
        import tempfile

        pwsh = _pwsh()
        if pwsh is None:
            self.skipTest("pwsh недоступен: платформенная ветка не проверяется")
        script = "$ErrorActionPreference = 'Stop'\n"
        script += f"Import-Module '{self.COMMON}' -Force\n"
        script += "$root = Join-Path ([System.IO.Path]::GetTempPath()) ('n8p-' + [guid]::NewGuid().ToString('N'))\n"
        script += "$journal = Join-Path $root 'journal'\n"
        script += "$secrets = Join-Path (Join-Path $root 'state') 'secrets'\n"
        script += "New-Item -ItemType Directory -Path $secrets -Force | Out-Null\n"
        script += "[System.IO.File]::WriteAllText((Join-Path $secrets 'MCP_BEARER.bin'), 'AAAA')\n"
        script += "Initialize-PerplInstaller -Root $root -JournalDir $journal\n"
        script += "try {\n"
        script += "    $state = Assert-PerplSecretReadable -Root $root -Name 'MCP_BEARER'\n"
        script += "    Write-Output ('STATE=' + $state)\n"
        script += "} catch {\n"
        script += "    Write-Output ('REFUSED=' + $_.Exception.Message)\n"
        script += "}\n"
        script += "$jp = Join-Path $journal 'install-journal.jsonl'\n"
        script += "if ([System.IO.File]::Exists($jp)) { Write-Output ('JOURNAL=' + [System.IO.File]::ReadAllText($jp)) }\n"
        script += "Remove-Item $root -Recurse -Force\n"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "probe.ps1"
            path.write_text(script, encoding="utf-8")
            run = subprocess.run(
                [pwsh, "-NoProfile", "-File", str(path)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
                check=False,
            )
        out = run.stdout or ""
        if os.name == "nt":
            # Windows: DPAPI есть, а блоб чужой — это отказ владельцу, не пропуск.
            self.assertIn("REFUSED=", out, out)
            self.assertIn("не читается под текущей учёткой", out)
            self.assertNotIn("unchecked-platform", out)
        else:
            self.assertIn("STATE=unchecked-platform", out, out)
            self.assertIn("JOURNAL=", out, out)
            journal = out.split("JOURNAL=", 1)[1]
            self.assertIn('"step":"bootstrap"', journal)
            self.assertIn('"readability":"unchecked-platform"', journal)

    def test_missing_secret_is_refused_with_the_path(self):
        import subprocess
        import tempfile

        pwsh = _pwsh()
        if pwsh is None:
            self.skipTest("pwsh недоступен: живой отказ по секрету не проверяется")
        script = "$ErrorActionPreference = 'Stop'\n"
        script += f"Import-Module '{self.COMMON}' -Force\n"
        script += "$root = Join-Path ([System.IO.Path]::GetTempPath()) ('n8-' + [guid]::NewGuid().ToString('N'))\n"
        script += "New-Item -ItemType Directory -Path (Join-Path $root 'state" + chr(92) + "secrets') -Force | Out-Null\n"
        script += "try {\n"
        script += "    Assert-PerplSecretReadable -Root $root -Name 'MCP_BEARER'\n"
        script += "    Write-Output 'NO-THROW'\n"
        script += "} catch {\n"
        script += "    Write-Output ('REFUSED=' + $_.Exception.Message)\n"
        script += "}\n"
        script += "Remove-Item $root -Recurse -Force\n"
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
        out = proc.stdout
        self.assertNotIn("NO-THROW", out, "отсутствующий секрет обязан давать отказ")
        self.assertIn("REFUSED=", out, proc.stderr[:400])
        self.assertIn("MCP_BEARER", out)
        self.assertIn("отсутствует в хранилище узла", out)



class TestDependencyChainApplied(unittest.TestCase):
    """Находка аудита CODE 1: установщик строит порядок старта из конфигурации.

    Замок донора цепочку не несёт (в нём только Postgres -> RPCSS), поэтому
    единственный источник — depend_on в config/example.json: установщик
    применяет его к живым службам и сверяет обратным чтением.
    """

    def test_tunnel_module_applies_depend_on_and_reads_it_back(self):
        t = module_text("11-tunnel.ps1")
        self.assertIn("$s.depend_on", t)
        self.assertIn("& sc.exe config $depSvc 'depend=' ($want -join '/')", t)
        self.assertIn("& sc.exe qc $depSvc", t)
        self.assertIn("порядок старта не построен", t)
        self.assertIn("dependency_service_absent:", t)
        self.assertIn("dependency_target_absent:", t)
        self.assertIn("dependencies = @{ applied = $depsApplied", t)
        # Порядок применяется один раз, в конце модуля, до возврата результата.
        self.assertEqual(t.count("& sc.exe config $depSvc 'depend='"), 1)

    def test_tunnel_module_creates_no_extra_step(self):
        t = module_text("11-tunnel.ps1")
        self.assertEqual(t.count("Invoke-PerplStep"), 1)

class TestResumeAfterRollback(unittest.TestCase):
    """Находка аудита Р1: возобновление после отката.

    Стек отката общий на весь прогон, поэтому красный шаг удаляет сделанное всеми
    прежними шагами, а их записи ok в журнале остаются. Повторный запуск пропускал
    такие шаги и падал на первом обращении к удалённым учёткам и каталогам. После
    правки событие rollback снимает зелёный статус со всех шагов: возобновление с
    пропуском после отката запрещено, установка повторяет шаги с начала.
    """

    COMMON = ROOT / "installer" / "fok" / "common.psm1"
    INSTALLER = ROOT / "installer" / "fok" / "install-fok.ps1"

    def test_rollback_event_clears_the_remembered_status(self):
        t = self.COMMON.read_text(encoding="utf-8-sig")
        self.assertIn("if ([string]$o.event -eq 'rollback') { $last = $null; continue }", t)
        self.assertIn("находка аудита Р1", t)
        head = self.INSTALLER.read_text(encoding="utf-8-sig")
        self.assertIn("После отката ни один шаг не считается ok", head)

    def test_rollback_resets_the_status_live(self):
        """Живой прогон по журналу: ok до отката не зеленит шаг после него."""
        import subprocess
        import tempfile

        pwsh = _pwsh()
        if pwsh is None:
            self.skipTest("pwsh недоступен: сброс статуса откатом не проверяется")
        script = r'''
$ErrorActionPreference = 'Stop'
Import-Module '__COMMON__' -Force
$root = Join-Path ([System.IO.Path]::GetTempPath()) ('r1-' + [guid]::NewGuid().ToString('N'))
$jd = Join-Path $root 'state'
New-Item -ItemType Directory -Path $jd -Force | Out-Null
$jp = Join-Path $jd 'install-journal.jsonl'
$lines = @(
    '{"ts":"t","event":"ok","step":"stub-a","data":{}}'
    '{"ts":"t","event":"ok","step":"stub-b","data":{}}'
    '{"ts":"t","event":"fail","step":"stub-c","data":{"error":"x"}}'
    '{"ts":"t","event":"rollback","step":"rollback#0","data":{"result":"ok"}}'
)
[System.IO.File]::WriteAllLines($jp, $lines)
Initialize-PerplInstaller -Root $root -JournalDir $jd
Write-Output ('BEFORE=' + [string](Get-PerplStepStatus -Step 'stub-a'))
Write-Output ('OTHER=' + [string](Get-PerplStepStatus -Step 'stub-b'))
[System.IO.File]::AppendAllText($jp, '{"ts":"t","event":"ok","step":"stub-a","data":{}}' + [string][char]10)
Write-Output ('AFTER=' + [string](Get-PerplStepStatus -Step 'stub-a'))
Remove-Item $root -Recurse -Force
'''.replace("__COMMON__", str(self.COMMON))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "probe.ps1"
            path.write_text(script, encoding="utf-8")
            run = subprocess.run(
                [pwsh, "-NoProfile", "-File", str(path)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
                check=False,
            )
        out = run.stdout or ""
        self.assertIn("BEFORE=\n", out + "\n", out)
        self.assertIn("OTHER=\n", out + "\n", out)
        self.assertIn("AFTER=ok", out, out)

    STUB_PASS = """# probe stub module {ident}
Invoke-PerplStep -Name 'stub-{ident}' -Body {{
    $runs = Join-Path $env:PROBE_DIR 'runs-{ident}.txt'
    [System.IO.File]::AppendAllText($runs, 'run' + [string][char]10)
    $m = Join-Path $env:PROBE_DIR 'made-{ident}.txt'
    [System.IO.File]::WriteAllText($m, 'made by {ident}')
    Register-PerplRollback -Undo {{ param($p) Remove-Item -LiteralPath $p -Force -ErrorAction SilentlyContinue }} -UndoArgs @($m)
    return @{{ made = $m }}
}}
"""

    STUB_FAIL_ONCE = """# probe stub module {ident}
Invoke-PerplStep -Name 'stub-{ident}' -Body {{
    $marker = Join-Path $env:PROBE_DIR 'once.txt'
    if (-not (Test-Path $marker)) {{
        [System.IO.File]::WriteAllText($marker, '1')
        throw 'first run is red'
    }}
    $runs = Join-Path $env:PROBE_DIR 'runs-{ident}.txt'
    [System.IO.File]::AppendAllText($runs, 'run' + [string][char]10)
    $m = Join-Path $env:PROBE_DIR 'made-{ident}.txt'
    [System.IO.File]::WriteAllText($m, 'made by {ident}')
    Register-PerplRollback -Undo {{ param($p) Remove-Item -LiteralPath $p -Force -ErrorAction SilentlyContinue }} -UndoArgs @($m)
    return @{{ made = $m }}
}}
"""

    def build_resume_package(self, tmp: Path, root: Path) -> Path:
        """Пакет, где последний модуль краснеет один раз, остальные проходят."""
        pkg = tmp / "pkg"
        pkg.mkdir(parents=True, exist_ok=True)
        for name in ("install-fok.ps1", "common.psm1", "config-validate.ps1"):
            (pkg / name).write_bytes((self.INSTALLER.parent / name).read_bytes())
        (pkg / "config").mkdir(parents=True, exist_ok=True)
        cfg = json.loads((ROOT / "config" / "example.json").read_text(encoding="utf-8-sig"))
        cfg["install_root"] = str(root)
        for name in ("schema.json", "example.json"):
            if name == "example.json":
                data = json.dumps(cfg, ensure_ascii=False, indent=2).encode("utf-8")
            else:
                data = (ROOT / "config" / name).read_bytes()
            (pkg / "config" / name).write_bytes(data)
            if os.name != "nt":
                (pkg / ("config\\" + name)).write_bytes(data)
        (pkg / "releases").mkdir(parents=True, exist_ok=True)
        (pkg / "releases" / "manifest.json").write_text(
            json.dumps({"manifest_version": 1, "created": "2026-12-30", "description": "probe stub", "entries": {}}),
            encoding="utf-8",
        )
        (pkg / "modules").mkdir(parents=True, exist_ok=True)
        names = orchestrator_module_list()
        for name in names:
            ident = re.sub(r"[^0-9a-z]+", "-", Path(name).stem).strip("-")
            template = self.STUB_FAIL_ONCE if name == names[-1] else self.STUB_PASS
            (pkg / "modules" / name).write_text(template.format(ident=ident), encoding="ascii")
        return pkg

    def test_second_run_after_a_red_step_does_not_skip_anything(self):
        """Живой прогон: после отката повторный запуск выполняет шаги заново."""
        import subprocess
        import tempfile

        pwsh = _pwsh()
        if pwsh is None:
            self.skipTest("pwsh недоступен: возобновление после отката не проверяется")
        tmp = Path(tempfile.mkdtemp(prefix="perpl-r1-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(tmp, ignore_errors=True))
        root = tmp / "root"
        (root / "state" / "secrets").mkdir(parents=True)
        secret = root / "state" / "secrets" / "MCP_BEARER.bin"
        if os.name == "nt":
            seal = (
                "$p = [System.Security.Cryptography.ProtectedData]::Protect("
                "[System.Text.Encoding]::UTF8.GetBytes('probe'), $null, "
                "[System.Security.Cryptography.DataProtectionScope]::CurrentUser); "
                "[System.IO.File]::WriteAllText('" + str(secret) + "', [Convert]::ToBase64String($p))"
            )
            sealed = subprocess.run(
                [pwsh, "-NoProfile", "-Command", seal],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, check=False,
            )
            if sealed.returncode != 0:
                self.skipTest("DPAPI-блоб секрета не создан: " + (sealed.stderr or "").strip())
        else:
            secret.write_text("AAAA", encoding="ascii")
        # Пункт 13 аудита 30.12.2026: предусловие проверяет все три ключа до
        # первого шага, поэтому временное хранилище получает и их. Иначе живой
        # прогон останавливался бы отказом раньше проверяемого сценария.
        for extra in ("DEEPSEEK_API_KEY", "NGROK_AUTHTOKEN"):
            extra_file = root / "state" / "secrets" / (extra + ".bin")
            if os.name == "nt":
                seal_extra = (
                    "$p = [System.Security.Cryptography.ProtectedData]::Protect("
                    "[System.Text.Encoding]::UTF8.GetBytes('probe'), $null, "
                    "[System.Security.Cryptography.DataProtectionScope]::CurrentUser); "
                    "[System.IO.File]::WriteAllText('" + str(extra_file) + "', [Convert]::ToBase64String($p))"
                )
                sealed_extra = subprocess.run(
                    [pwsh, "-NoProfile", "-Command", seal_extra],
                    capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, check=False,
                )
                if sealed_extra.returncode != 0:
                    self.skipTest("DPAPI-блоб секрета не создан: " + (sealed_extra.stderr or "").strip())
            else:
                extra_file.write_text("AAAA", encoding="ascii")
        pkg = self.build_resume_package(tmp, root)
        journal_dir = tmp / "state"
        made = tmp / "made"
        made.mkdir()
        script = (
            "function global:Get-NetTCPConnection { param([int]$LocalPort,[string]$State) return @() }\n"
            f". '{pkg / 'install-fok.ps1'}' -Root '{root}' -JournalDir '{journal_dir}' "
            f"-ConfigPath '{pkg / 'config' / 'example.json'}'\n"
        )
        env = dict(os.environ)
        env["PROBE_DIR"] = str(made)
        for _ in range(3):
            subprocess.run(
                [pwsh, "-NoProfile", "-Command", script],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180, check=False, env=env,
            )
        events = []
        journal_path = journal_dir / "install-journal.jsonl"
        for line in journal_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                events.append(json.loads(line))
        first = re.sub(r"[^0-9a-z]+", "-", Path(orchestrator_module_list()[0]).stem).strip("-")
        self.assertTrue([e for e in events if e["event"] == "fail"], "первый прогон должен быть красным")
        self.assertTrue([e for e in events if e["event"] == "rollback"], "красный шаг обязан откатить сделанное")
        runs = (made / f"runs-{first}.txt").read_text(encoding="utf-8").split()
        self.assertEqual(len(runs), 2, f"первый шаг обязан отработать дважды: {runs}")
        # Третий запуск идёт по журналу, где откат уже погашен успешным повтором:
        # шаги зелёные и пропускаются. Это правильное поведение, а не дыра, поэтому
        # откат не должен запрещать пропуск навсегда.
        completes = [i for i, e in enumerate(events) if e["step"] == "install-fok.complete" and e["event"] == "ok"]
        self.assertEqual(len(completes), 2, f"установка обязана дойти до конца дважды: {completes}")
        before = [e["step"] for e in events[:completes[0]] if e["event"] == "skip"]
        self.assertEqual(before, [], f"до успешного повтора пропусков быть не должно: {before}")
        after = [e["step"] for e in events[completes[0] + 1:] if e["event"] == "skip"]
        self.assertEqual(len(after), len(orchestrator_module_list()), f"третий запуск обязан пропустить все шаги: {after}")
        self.assertTrue(all(str(st).startswith("stub-") for st in after), after)


class TestEngineModelKeyAndLiveness(unittest.TestCase):
    """Движок без обёртки хранилища: ключ необязательным маркером, готовность — ответ модели.

    Решение архитектора 30.12.2026 (вариант Е1 с поправкой): отсутствие ключа
    установку не останавливает и называется в отчёте, доставленный ключ и
    молчащая модель — красное.
    """

    def test_engine_key_is_an_optional_marker(self):
        t = module_text("09-engine.ps1")
        self.assertIn("$optCfg = $svc.optional_markers", t)
        self.assertIn("ENV_NAME=vault:SECRET_NAME", t)
        self.assertIn("Read-PerplSecretValue -Name $secretName", t)
        self.assertIn("Get-PerplOptionalMarkerAbsentText", t)
        self.assertIn("$keyPresent", t)

    def test_engine_wrapper_does_not_run_the_vault(self):
        t = (ROOT / "bin" / "start-opencode.cmd").read_text(encoding="ascii")
        self.assertNotIn("agentsecrets", t.lower())
        self.assertIn("cmd /c C:\\Perpl_onprem\\bin\\start-opencode-inner.cmd", t)

    def test_engine_proves_the_model_answer(self):
        # Живая проба движка 2.6.4 (30.12.2026): /session отвечает 405, сессия
        # открывается POST /api/session под базовой авторизацией, сообщение
        # уходит в /prompt, ответ читается из списка сообщений. Прежние пути
        # закрепляли неверный вызов.
        t = module_text("09-engine.ps1")
        self.assertIn("$api + '/api/session'", t)
        self.assertIn("Invoke-RestMethod -Uri ($api + '/api/session') -Method Post -Headers $engineHeaders", t)
        self.assertIn("'/api/session/' + $sid + '/prompt'", t)
        self.assertIn("'/api/session/' + $sid + '/message'", t)
        self.assertIn("Read-PerplSecretValue -Name 'OPENCODE_SERVER_PASSWORD'", t)
        self.assertIn("'Basic ' + [Convert]::ToBase64String", t)
        self.assertIn("$sid = [string]$session.data.id", t)
        self.assertIn("$result.model_alive = $true", t)
        self.assertIn("$result.model_state = 'answered'", t)
        self.assertIn("engine model did not answer", t)
        self.assertIn("engine model returned no text answer", t)

    def test_engine_absent_key_is_reported_not_silent(self):
        t = module_text("09-engine.ps1")
        self.assertIn("$result.model_alive = $false", t)
        self.assertIn("$result.model_state = 'key_absent'", t)
        self.assertIn("Get-PerplEngineModelWithoutKeyText", t)
        c = COMMON.read_text(encoding="utf-8-sig")
        self.assertIn("движок поднят, модель без ключа не отвечает", c)
        i = (ROOT / "installer" / "fok" / "install-fok.ps1").read_text(encoding="utf-8-sig")
        self.assertIn("Get-PerplEngineModelWithoutKeyText", i)

    def test_both_report_helpers_are_exported(self):
        # Найдено при реализации Е1: помощник отчёта о необязательном маркере
        # вызывался модулем 08, но не был в Export-ModuleMember, то есть живой
        # прогон упал бы на отсутствии имени. Оба помощника обязаны быть в списке.
        c = COMMON.read_text(encoding="utf-8-sig")
        export = c[c.index("Export-ModuleMember"):]
        self.assertIn("Get-PerplOptionalMarkerAbsentText", export)
        self.assertIn("Get-PerplEngineModelWithoutKeyText", export)

    def test_example_config_carries_engine_key_marker(self):
        d = json.loads((ROOT / "config" / "example.json").read_text(encoding="utf-8"))
        svc = [s for s in d["services"] if s["name"] == "perpl-engine"][0]
        self.assertEqual(svc["optional_markers"], ["DEEPSEEK_API_KEY=vault:DEEPSEEK_API_KEY"])
        # Ключ необязателен: в обязательном окружении службы его быть не должно.
        self.assertNotIn("DEEPSEEK_API_KEY", json.dumps(svc.get("environment", {})))


class TestLimitStepVerifiesNodeIdentity(unittest.TestCase):
    """Поручение архитектора 01.01.2027, пункт бэклога 1: шаг ограничителя берёт
    node.exe по полному пути, но личность бинарника не сверял. Подменённый или
    обрезанный node.exe доходил до создания службы, и отказ выглядел падением
    node, а не подменой файла. 04-nssm и 05-ngrok сверяют пару size_bytes +
    sha256 с манифестом; шаг ограничителя обязан делать то же самое.
    """

    SLICE_START = "$nodeEntry = $m.manifest.entries.node"
    SLICE_END = "$result.node = $nodeExe"
    DIST = "node-v22.24.0-win-x64"

    def slice_text(self) -> str:
        t = module_text("09-limit.ps1")
        start = t.index(self.SLICE_START)
        end = t.index(self.SLICE_END) + len(self.SLICE_END)
        return t[start:end]

    def test_the_step_compares_size_and_sha_with_the_manifest(self):
        s = self.slice_text()
        self.assertIn("Get-PerplFileHash -Path $nodeExe", s,
                      "шаг не считает отпечаток установленного node.exe")
        self.assertIn("$nodeEntry.size_bytes", s, "нет сверки размера с манифестом")
        self.assertIn("$nodeEntry.sha256.ToUpper()", s, "нет сверки sha256 с манифестом")

    def test_the_refusal_names_the_replaced_binary(self):
        s = self.slice_text()
        self.assertIn("node.exe does not match the manifest", s,
                      "отказ не называет подмену бинарника")
        self.assertIn("$nodeExe", s.split("node.exe does not match the manifest", 1)[1],
                      "отказ не называет путь к несовпавшему файлу")

    def test_the_comparison_stands_before_the_runtime_is_reported(self):
        t = module_text("09-limit.ps1")
        absent = t.index("node is absent: $nodeExe")
        check = t.index("Get-PerplFileHash -Path $nodeExe")
        report = t.index("$result.node = $nodeExe")
        self.assertLess(absent, check, "сверка стоит раньше проверки наличия файла")
        self.assertLess(check, report,
                        "шаг сообщает о node.exe до сверки личности: подмена прошла бы")

    def live_slice(self, payload: bytes, entry: dict) -> str:
        """Живой прогон среза шага на подставном корне: подменённый node.exe."""
        import json as jsonlib
        import subprocess
        import tempfile

        pwsh = _pwsh()
        if not pwsh:
            self.skipTest("pwsh не найден")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "root"
            (root / "releases" / "node" / self.DIST).mkdir(parents=True)
            (root / "releases" / "node" / self.DIST / "node.exe").write_bytes(payload)
            script = (
                "$ErrorActionPreference = 'Stop'\n"
                "Import-Module " + _ps_literal(str(ROOT / "installer" / "fok" / "common.psm1")) + " -Force\n"
                "$root = " + _ps_literal(str(root)) + "\n"
                "$m = " + _ps_literal(jsonlib.dumps({"manifest": {"entries": {"node": entry}}})) + " | ConvertFrom-Json\n"
                "$result = @{}\n"
                "try {\n"
                + self.slice_text() + "\n"
                "'NODE=' + $result.node\n"
                "} catch { 'THROW=' + $_.Exception.Message }\n"
            )
            path = Path(td) / "run.ps1"
            path.write_text(script, encoding="utf-8")
            out = subprocess.run([pwsh, "-NoProfile", "-NonInteractive", "-File", str(path)],
                                 capture_output=True, text=True, timeout=180)
        return out.stdout or ""

    def test_live_replaced_node_is_refused(self):
        payload = b"substituted node\n"
        entry = {
            "version": "22.24.0",
            "dist": self.DIST,
            "size_bytes": 87428936,
            "sha256": "F691BE7900000000000000000000000000000000000000000000000000000000",
        }
        text = self.live_slice(payload, entry)
        throws = [ln for ln in text.splitlines() if ln.startswith("THROW=")]
        self.assertEqual(len(throws), 1, "подменённый node.exe не отказал: " + text[-600:])
        self.assertIn("node.exe does not match the manifest", throws[0],
                      "отказ не называет подмену бинарника: " + throws[0])
        self.assertIn("node.exe", throws[0], "отказ не называет файл: " + throws[0])
        self.assertNotIn("NODE=", text, "шаг сообщил о node.exe, не сверив личность: " + text[-600:])

    def test_live_matching_node_passes(self):
        import hashlib

        payload = b"node payload\n"
        entry = {
            "version": "22.24.0",
            "dist": self.DIST,
            "size_bytes": len(payload),
            "sha256": hashlib.sha256(payload).hexdigest().upper(),
        }
        text = self.live_slice(payload, entry)
        self.assertNotIn("THROW=", text, "совпавший node.exe отвергнут: " + text[-600:])
        nodes = [ln for ln in text.splitlines() if ln.startswith("NODE=")]
        self.assertEqual(len(nodes), 1, "шаг не вернул путь node.exe: " + text[-600:])
        self.assertTrue(nodes[0].endswith("node.exe"), nodes[0])


class TestLimiterStep(unittest.TestCase):
    """Задача И: ограничитель perpl-limit в составе пакета FOK.

    Решение архитектора 30.12.2026: лимитер входит в пакет, стоит впереди моста
    и держит порт публичного входа 8099, мост переезжает на 8100 — порядок
    донора laptop_2. Проверки статические: текст модуля, конфигурация, проводка.
    """

    def test_module_is_one_step_named_limit(self):
        t = module_text("09-limit.ps1")
        self.assertEqual(t.count("Invoke-PerplStep -Name 'limit'"), 1)

    def test_module_requires_the_limiter_file_and_node(self):
        t = module_text("09-limit.ps1")
        self.assertIn("tools\\mcp-limit.js", t)
        self.assertIn("$m.manifest.entries.node", t)
        self.assertIn("Assert-PerplManifestEntry -Entry $nodeEntry -Name 'node'", t)

    def test_module_refuses_equal_ports_and_needs_a_running_bridge(self):
        t = module_text("09-limit.ps1")
        self.assertIn("if ($upPort -eq $port)", t)
        self.assertIn("Get-Service -Name 'perpl-bridge'", t)

    def test_every_journal_and_state_path_lives_under_state(self):
        t = module_text("09-limit.ps1")
        for name in (
            "LIMIT_STATE",
            "LIMIT_JOURNAL",
            "LIMIT_MARK_JOURNAL",
            "LIMIT_ACCESS_JOURNAL",
            "LIMIT_REG",
            "LIMIT_DELIVERY_ATTEMPTS_DIR",
            "LIMIT_PARAMS",
        ):
            self.assertIn(name + " = ", t, name)
        # Цель — пути под state\ FOK, а не каталог запуска службы и не донор.
        self.assertIn("Join-Path $stateDir", t)

    def test_donor_path_stays_in_comments_and_module_is_pure_ascii(self):
        # Дорожка донора упоминается только как справка о снятой живой форме,
        # ни одна рабочая строка не должна на неё опираться.
        t = module_text("09-limit.ps1")
        hits = [ln for ln in t.splitlines() if "C:\\Perpl_onprem" in ln]
        self.assertTrue(hits, "справка о доноре пропала из модуля")
        for ln in hits:
            self.assertTrue(ln.lstrip().startswith("#"), ln)
        raw = (MODULES / "09-limit.ps1").read_bytes()
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), "BOM в модуле")
        raw.decode("ascii")

    def test_limiter_stands_between_bridge_and_tunnel(self):
        t = (ROOT / "installer" / "fok" / "install-fok.ps1").read_text(encoding="utf-8-sig")
        block = t.split("$modules = @(", 1)[1].split("\n)", 1)[0]
        self.assertLess(block.index("09-bridge.ps1"), block.index("09-limit.ps1"))
        self.assertLess(block.index("09-limit.ps1"), block.index("11-tunnel.ps1"))

    def test_uninstall_removes_the_limiter_before_the_bridge(self):
        t = (ROOT / "installer" / "fok" / "uninstall-fok.ps1").read_text(encoding="utf-8-sig")
        self.assertIn("'perpl-limit'", t)
        self.assertLess(t.index("'perpl-limit'"), t.index("'perpl-bridge'"))

    def test_config_declares_the_limiter_and_moves_the_bridge(self):
        d = json.loads((ROOT / "config" / "example.json").read_text(encoding="utf-8"))
        by_name = {s["name"]: s for s in d["services"]}
        self.assertEqual(by_name["perpl-limit"]["account"], "perpl_svc")
        self.assertEqual(by_name["perpl-limit"]["port"], 8099)
        self.assertEqual(by_name["perpl-limit"]["bind"], "127.0.0.1")
        self.assertEqual(by_name["perpl-bridge"]["port"], 8100)

    def test_params_example_carries_the_keys_the_limiter_reads(self):
        d = json.loads((ROOT / "config" / "limit-params.example.json").read_text(encoding="utf-8"))
        g = d["limitguard"]
        for key in ("requests_per_minute", "burst", "call_bytes", "concurrent", "mode"):
            self.assertIn(key, g, key)
        self.assertIn(g["mode"], ("count", "enforce"))
        for key in ("requests_per_minute", "burst", "call_bytes", "concurrent"):
            self.assertGreater(g[key], 0, key)
        self.assertIn("bridge_ttl_minutes", d["sessions"])

    def test_acceptance_requires_the_limiter_and_no_longer_forbids_it(self):
        text = module_text("91-acceptance-82.ps1")
        self.assertIn("limiter_absent", text)
        self.assertIn("limiter_not_running", text)
        self.assertIn("port_not_owned_by_limiter", text)
        self.assertNotIn("limiter_present_on_fok", text)
        checklist = json.loads(
            (ROOT / "installer" / "fok" / "acceptance-8.2-checklist.json").read_text(encoding="utf-8")
        )
        crit = [c for c in checklist["criteria"] if c["id"] == "W82-10"][0]
        self.assertIn("limiter_absent", crit["fail_codes"])
        self.assertNotIn("limiter_present_on_fok", crit["fail_codes"])

    def test_tunnel_publishes_the_limiter_port_not_the_bridge_port(self):
        # Найдено при реализации И: туннель брал порт моста из конфигурации, а
        # после переезда моста на 8100 это опубликовало бы мост напрямую, мимо
        # ограничителя. Публикуется порт ограничителя — публичный вход стека.
        t = module_text("11-tunnel.ps1")
        self.assertIn("if ([string]$s.name -eq 'perpl-limit') { $entrySvc = $s }", t)
        self.assertNotIn("$bridgePort", t)
        self.assertNotIn("$bridgeSvc", t)

    def test_profile_records_the_limiter_as_a_component_and_its_port(self):
        # Профиль узла перечисляет компоненты по списку служб: без записи
        # perpl-limit ограничитель молча выпал бы из описи узла.
        t = module_text("13-profile.ps1")
        self.assertIn("'perpl-limit'          = 'mcp-limit'", t)
        self.assertIn("'mcp-limit'       = ", t)
        self.assertIn("component = 'mcp-limit'", t)
        self.assertIn("component = 'mcp-bridge'; exposure = 'local'; note = 'bridge listener on loopback", t)


class TestPythonOnNodePathIsRecorded(unittest.TestCase):
    """Приёмка фиксирует, что отдаёт where python на узле.

    Закреплённый интерпретатор установщика лежит в releases\\python и на PATH
    узла не попадает: службы и задачи зовут его абсолютным путём. На чистом
    узле where python отдаёт заглушку Store в WindowsApps (нулевой файл, код
    9009), и приёмка обязана записать этот факт в отчёт, а не молчать.
    """

    def test_acceptance_records_python_path_resolution(self):
        text = module_text("90-acceptance.ps1")
        self.assertIn("where.exe python", text)
        self.assertIn("python_on_path=pinned", text)
        self.assertIn("python_on_path=absent", text)
        self.assertIn("else { $notes += \"python_on_path=$firstPy\" }", text)

    def test_missing_path_entry_is_note_not_failure(self):
        text = module_text("90-acceptance.ps1")
        block = text.split("3а. python по PATH", 1)[1].split("# 4. Туннель", 1)[0]
        self.assertNotIn("$fails +=", block)


class TestBootstrapLauncher(unittest.TestCase):
    """Однострочный запускатор загрузчика в пакете.

    Политика исполнения узла может запрещать .ps1, поэтому рядом с загрузчиком
    едет .cmd, который зовёт его с -NoProfile -ExecutionPolicy Bypass. Точка
    входа остаётся bootstrap-fok.ps1: самоперезапуск загрузчика отклонён, и
    запускатор его не изображает. В пакет запускатор не входит (пункт 5 P4E
    30.12.2026): пакет не должен звать файл, доступный только из репозитория.
    """

    def setUp(self):
        self.path = ROOT / "installer" / "fok" / "run-bootstrap.cmd"

    def test_launcher_ships_in_the_repository(self):
        self.assertTrue(self.path.exists())

    def test_launcher_calls_bootstrap_with_policy_bypass(self):
        text = self.path.read_text(encoding="utf-8")
        self.assertIn(
            'powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "%~dp0bootstrap-fok.ps1" %*',
            text,
        )

    def test_launcher_is_not_part_of_the_package(self):
        # Пункт 5 P4E 30.12.2026: запускатор звал bootstrap-fok.ps1, которого в
        # пакете нет, — круг «пакет зовёт файл из репозитория». В пакет он больше
        # не едет, точка входа — загрузчик из репозитория или сети.
        builder = (ROOT / "tools" / "build-fok-package.ps1").read_text(encoding="utf-8-sig")
        self.assertNotIn("dst = 'run-bootstrap.cmd'", builder)

    def test_launcher_does_not_start_a_second_bootstrap(self):
        text = self.path.read_text(encoding="utf-8").lower()
        self.assertNotIn("start ", text)
        self.assertNotIn("-command", text)


class TestEngineTargetConfig(unittest.TestCase):
    """Шаг 09-engine кладёт целевой opencode.jsonc из шаблона пакета.

    Решение архитектора 30.12.2026: политика узла — шаблон репозитория с
    запретом shell, кроме prefect-run.cmd. Существующий файл не трогается,
    после записи политика читается обратно: непрочитанный запрет не запрет.
    """

    def setUp(self):
        self.text = module_text("09-engine.ps1")

    def test_target_is_the_path_the_engine_reads(self):
        # Живой GET /api/config движка 2.6.4 (30.12.2026) называет
        # C:\ProgramData\opencode\opencode.jsonc первым читаемым документом.
        # Файл config\opencode.jsonc установки движок не читает, поэтому запрет
        # shell там ничего не запрещал (блокер 2 P4E).
        self.assertIn("$cfgDest = Join-Path $env:ProgramData 'opencode\\opencode.jsonc'", self.text)
        self.assertNotIn("$cfgDest = Join-Path $root 'config\\opencode.jsonc'", self.text)

    def test_template_is_placed_when_absent(self):
        self.assertIn("$cfgDest = Join-Path $env:ProgramData 'opencode\\opencode.jsonc'", self.text)
        self.assertIn("$cfgSrc = Join-Path $pkgDir 'config\\opencode.jsonc'", self.text)
        self.assertIn("Copy-Item -LiteralPath $cfgSrc -Destination $cfgDest -Force", self.text)
        self.assertIn("$result.opencode_config = 'written'", self.text)

    def test_existing_config_is_not_touched(self):
        self.assertIn("$result.opencode_config = 'present'", self.text)
        block = self.text.split("$cfgDest = Join-Path $env:ProgramData 'opencode\\opencode.jsonc'", 1)[1]
        present = block.split("} else {", 1)[0]
        self.assertNotIn("Copy-Item", present)
        self.assertNotIn("Set-Content", present)

    def test_read_back_checks_the_shell_ban(self):
        self.assertIn("opencode config read-back failed", self.text)
        self.assertIn("prefect-run", self.text)

    def test_template_ships_in_the_package(self):
        builder = (ROOT / "tools" / "build-fok-package.ps1").read_text(encoding="utf-8-sig")
        self.assertIn("bootstrap\\opencode.config.template.jsonc'; dst = 'config\\opencode.jsonc'", builder)


class SkipStatusAndPortOwnerTests(unittest.TestCase):
    """Находки P4E по окну 1.5.22: пропуск не меняет статус, порт своей службы не блокер.

    Оба дефекта подтверждены на живом прогоне 1.5.22: третий запуск повторял шаг,
    потому что событие skip перезаписывало ok, а проверка портов отказывала на
    портах, которые держат собственные службы стека после красной приёмки кодом 3.
    """

    COMMON = ROOT / "installer" / "fok" / "common.psm1"
    INSTALLER = ROOT / "installer" / "fok" / "install-fok.ps1"

    def test_skip_does_not_rewrite_the_ok_status(self):
        t = self.COMMON.read_text(encoding="utf-8-sig")
        rollback = "if ([string]$o.event -eq 'rollback') { $last = $null; continue }"
        skip = "if ([string]$o.event -eq 'skip') { continue }"
        step = "if ($o.step -eq $Step) { $last = $o.event }"
        for line in (rollback, skip, step):
            self.assertIn(line, t)
        self.assertLess(t.index(rollback), t.index(skip))
        self.assertLess(t.index(skip), t.index(step))
        self.assertIn("Пропуск статус не меняет (находка P4E по окну 1.5.22)", t)

    def test_service_step_map_names_every_stack_service(self):
        t = self.COMMON.read_text(encoding="utf-8-sig")
        self.assertIn("function Get-PerplServiceStepMap {", t)
        expected = {
            "AgentSecretsPostgres": "agentsecrets",
            "AgentSecretsKeychain": "agentsecrets",
            "AgentSecretsApi": "secrets",
            "AgentSecretsOpaque": "secrets",
            "perpl-prefect": "prefect",
            "perpl-worker": "prefect",
            "perpl-bridge": "bridge",
            "perpl-engine": "engine",
            "perpl-limit": "limit",
            "perpl-watchdog-fok": "watchdogs",
            "perpl-ngrok-fok": "tunnel",
            "perpl-ngrok-bridge": "tunnel",
        }
        for svc, step in expected.items():
            self.assertIn("'%s' = '%s'" % (svc, step), t)
        exported = t.split("Export-ModuleMember -Function")[1]
        self.assertIn("Get-PerplServiceStepMap", exported)

    def test_unknown_owner_stays_a_blocker(self):
        t = self.COMMON.read_text(encoding="utf-8-sig")
        self.assertIn("if (-not $OwnServices.ContainsKey($svcKey)) { $foreign++; continue }", t)
        self.assertIn("if ([string]::IsNullOrWhiteSpace($svcKey)) { $foreign++; continue }", t)
        # Пустой ответ Get-CimInstance не должен превращаться в исключение о
        # свойстве: иначе неизвестный владелец порта ломает проверку вместо отказа.
        self.assertIn(
            "-ErrorAction SilentlyContinue | Where-Object { $null -ne $_ })", t
        )

    def test_port_check_keeps_the_refusal_text(self):
        t = self.COMMON.read_text(encoding="utf-8-sig")
        self.assertIn('throw "порт $Port занят (pid $holdersText), блокирует: $What"', t)
        self.assertIn("[hashtable]$OwnServices = @{}", t)

    def test_installer_hands_the_service_map_to_the_port_check(self):
        head = self.INSTALLER.read_text(encoding="utf-8-sig")
        self.assertIn("$portStepMap = Get-PerplServiceStepMap", head)
        self.assertIn("-OwnServices $portStepMap", head)
        self.assertLess(head.index("$portStepMap = Get-PerplServiceStepMap"), head.index("-OwnServices $portStepMap"))

    PROBE_SKIP = r"""# probe: три запуска подряд одного шага
$ErrorActionPreference = 'Stop'
Import-Module '__COMMON__' -Force
$root = Join-Path ([System.IO.Path]::GetTempPath()) ('sk-' + [guid]::NewGuid().ToString('N'))
$jd = Join-Path $root 'state'
New-Item -ItemType Directory -Path $jd -Force | Out-Null
Initialize-PerplInstaller -Root $root -JournalDir $jd
$env:PROBE_DIR = $root
for ($i = 1; $i -le 3; $i++) {
    Invoke-PerplStep -Name 'stub-a' -Body {
        [System.IO.File]::AppendAllText((Join-Path $env:PROBE_DIR 'runs.txt'), ('run' + [string][char]10))
        return @{ made = 'x' }
    }
}
$lines = @([System.IO.File]::ReadAllLines((Join-Path $root 'runs.txt')))
Write-Output ('RUNS=' + $lines.Count)
Write-Output ('STATUS_AFTER=' + [string](Get-PerplStepStatus -Step 'stub-a'))
$jr = @([System.IO.File]::ReadAllLines((Join-Path $jd 'install-journal.jsonl')) | ForEach-Object { ($_ | ConvertFrom-Json).event + ':' + ($_ | ConvertFrom-Json).step })
Write-Output ('JOURNAL=' + ($jr -join ','))
[System.IO.File]::AppendAllText((Join-Path $jd 'install-journal.jsonl'), '{"ts":"t","event":"rollback","step":"rollback#0","data":{}}' + [string][char]10)
Write-Output ('STATUS_AFTER_ROLLBACK=' + [string](Get-PerplStepStatus -Step 'stub-a'))
Remove-Item $root -Recurse -Force
"""

    PROBE_PORTS = r"""# probe: владелец порта - своя служба, чужая служба, неизвестный
$ErrorActionPreference = 'Stop'
Import-Module '__COMMON__' -Force
$root = Join-Path ([System.IO.Path]::GetTempPath()) ('pt-' + [guid]::NewGuid().ToString('N'))
$jd = Join-Path $root 'state'
New-Item -ItemType Directory -Path $jd -Force | Out-Null
Initialize-PerplInstaller -Root $root -JournalDir $jd
function global:Get-NetTCPConnection {
    param([int]$LocalPort, [string]$State)
    if ($env:PORT_FREE -eq '1') { return $null }
    return [pscustomobject]@{ LocalPort = $LocalPort; State = $State; OwningProcess = 4242 }
}
function global:Get-CimInstance {
    param([string]$ClassName, [string]$Filter)
    if ($ClassName -eq 'Win32_Service') {
        if ($env:SCEN -eq 'own' -or $env:SCEN -eq 'ownnostep') { return [pscustomobject]@{ Name = 'perpl-limit'; ProcessId = 4242 } }
        if ($env:SCEN -eq 'foreign') { return [pscustomobject]@{ Name = 'W3SVC'; ProcessId = 4242 } }
        return $null
    }
    if ($ClassName -eq 'Win32_Process') { return [pscustomobject]@{ ProcessId = 4242; ParentProcessId = 0 } }
    return $null
}
function Set-Journal([string]$events) { [System.IO.File]::WriteAllText((Join-Path $jd 'install-journal.jsonl'), $events) }
$nl = [string][char]10
$map = Get-PerplServiceStepMap
Write-Output ('MAP_SIZE=' + $map.Count)
$env:PORT_FREE = '0'
$env:SCEN = 'own'
Set-Journal ('{"ts":"t","event":"start","step":"limit","data":{}}' + $nl + '{"ts":"t","event":"ok","step":"limit","data":{}}' + $nl)
try { Assert-PerplPortFree -Port 8099 -What 'port 8099' -OwnServices $map; Write-Output 'OWN_OK=no-throw' } catch { Write-Output ('OWN_OK=throw:' + $_.Exception.Message) }
$env:SCEN = 'ownnostep'
Set-Journal ('{"ts":"t","event":"fail","step":"limit","data":{"error":"x"}}' + $nl)
try { Assert-PerplPortFree -Port 8099 -What 'port 8099' -OwnServices $map; Write-Output 'OWN_NOSTEP=no-throw' } catch { Write-Output ('OWN_NOSTEP=throw:' + $_.Exception.Message) }
$env:SCEN = 'foreign'
Set-Journal ('{"ts":"t","event":"ok","step":"limit","data":{}}' + $nl)
try { Assert-PerplPortFree -Port 8099 -What 'port 8099' -OwnServices $map; Write-Output 'FOREIGN=no-throw' } catch { Write-Output ('FOREIGN=throw:' + $_.Exception.Message) }
$env:SCEN = 'unknown'
try { Assert-PerplPortFree -Port 8099 -What 'port 8099' -OwnServices $map; Write-Output 'UNKNOWN=no-throw' } catch { Write-Output ('UNKNOWN=throw:' + $_.Exception.Message) }
$env:PORT_FREE = '1'
try { Assert-PerplPortFree -Port 8099 -What 'port 8099' -OwnServices $map; Write-Output 'FREE=no-throw' } catch { Write-Output ('FREE=throw:' + $_.Exception.Message) }
$env:PORT_FREE = '0'
$env:SCEN = 'own'
try { Assert-PerplPortFree -Port 8099 -What 'port 8099'; Write-Output 'NOMAP=no-throw' } catch { Write-Output ('NOMAP=throw:' + $_.Exception.Message) }
Remove-Item $root -Recurse -Force
"""

    def _run_probe(self, script: str) -> str:
        import subprocess
        import tempfile

        pwsh = _pwsh()
        if pwsh is None:
            self.skipTest("pwsh недоступен: живая проба не проверяется")
        text = script.replace("__COMMON__", str(self.COMMON))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "probe.ps1"
            path.write_text(text, encoding="utf-8")
            run = subprocess.run(
                [pwsh, "-NoProfile", "-File", str(path)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=180,
                check=False,
            )
        out = run.stdout or ""
        self.assertEqual(run.returncode, 0, out + (run.stderr or ""))
        return out

    def test_three_runs_keep_the_step_green_live(self):
        out = self._run_probe(self.PROBE_SKIP)
        self.assertIn("RUNS=1", out)
        self.assertIn("STATUS_AFTER=ok", out)
        self.assertIn("JOURNAL=start:stub-a,ok:stub-a,skip:stub-a,skip:stub-a", out)
        self.assertIn("STATUS_AFTER_ROLLBACK=\n", out + "\n")

    def test_port_owner_cases_live(self):
        out = self._run_probe(self.PROBE_PORTS)
        refusal = "throw:порт 8099 занят (pid 4242), блокирует: port 8099"
        self.assertIn("MAP_SIZE=12", out)
        self.assertIn("OWN_OK=no-throw", out)
        self.assertIn("OWN_NOSTEP=" + refusal, out)
        self.assertIn("FOREIGN=" + refusal, out)
        self.assertIn("UNKNOWN=" + refusal, out)
        self.assertIn("FREE=no-throw", out)
        self.assertIn("NOMAP=" + refusal, out)
        self.assertNotIn("cannot be found", out)

    def test_port_owner_climbs_without_four_level_limit(self):
        # Блокер 1 P4E (31.12.2026): подъём «до четырёх уровней» не находил
        # службу, когда слушающий процесс пятый или седьмой в цепочке. Живой
        # замер на laptop_2: 8100 — пятая ступень, 4200 — седьмая, 4096 —
        # шестая, и свои порты считались чужими (exit 2 на повторе).
        t = self.COMMON.read_text(encoding="utf-8-sig")
        self.assertNotIn("$i -lt 4", t)
        self.assertIn("$i -lt 16", t)
        self.assertIn("if ($visited.Contains($procId)) { break }", t)
        self.assertIn("$visited.Add($procId)", t)
        self.assertIn("if ([datetime]$parentCreated -gt [datetime]$childCreated) { break }", t)

    def test_port_owner_long_chains_live(self):
        out = self._run_probe(self.PROBE_PORT_CHAIN)
        # Своя служба на пятой и на седьмой ступени цепочки узнаётся, и порт не
        # считается занятым: до правки подъём обрывался на четырёх уровнях.
        self.assertIn("CHAIN5=no-throw", out)
        self.assertIn("CHAIN7=no-throw", out)
        # Чужая цепочка без службы, переиспользованный номер процесса и петля
        # родительских ссылок остаются отказом: подъём не выдумывает службу и не
        # зацикливается.
        self.assertIn("FOREIGN=throw:", out)
        self.assertIn("REUSED=throw:", out)
        self.assertIn("CYCLE=throw:", out)

    PROBE_PORT_CHAIN = r"""# probe: подъём по родителям до службы на длинной цепочке
$ErrorActionPreference = 'Stop'
Import-Module '__COMMON__' -Force
$root = Join-Path ([System.IO.Path]::GetTempPath()) ('pc-' + [guid]::NewGuid().ToString('N'))
$jd = Join-Path $root 'state'
New-Item -ItemType Directory -Path $jd -Force | Out-Null
Initialize-PerplInstaller -Root $root -JournalDir $jd
$nl = [string][char]10
[System.IO.File]::WriteAllText((Join-Path $jd 'install-journal.jsonl'), ('{"ts":"t","event":"ok","step":"bridge","data":{}}' + $nl + '{"ts":"t","event":"ok","step":"prefect","data":{}}' + $nl))
function global:Get-NetTCPConnection {
    param([int]$LocalPort, [string]$State)
    return [pscustomobject]@{ LocalPort = $LocalPort; State = $State; OwningProcess = [int]$global:LEAF }
}
function global:Get-CimInstance {
    param([string]$ClassName, [string]$Filter)
    $num = [int]($Filter -replace '[^0-9]', '')
    if ($ClassName -eq 'Win32_Service') {
        if ($global:MOCK_SVC.ContainsKey($num)) { return [pscustomobject]@{ Name = [string]$global:MOCK_SVC[$num]; ProcessId = $num } }
        return $null
    }
    if ($ClassName -eq 'Win32_Process') {
        if ($global:MOCK_PROC.ContainsKey($num)) {
            $n = $global:MOCK_PROC[$num]
            return [pscustomobject]@{ ProcessId = $num; ParentProcessId = [int]$n.parent; CreationDate = [datetime]$n.created }
        }
        return $null
    }
    return $null
}
$global:MOCK_SVC = @{}
$global:MOCK_PROC = @{}
# Цепочка 5 уровней: 105 -> 104 -> 103 -> 102 -> 101(служба perpl-bridge).
for ($k = 0; $k -lt 5; $k++) {
    $p = 101 + $k
    $parent = $(if ($k -eq 0) { 0 } else { $p - 1 })
    $global:MOCK_PROC[$p] = @{ parent = $parent; created = ('2026-12-31T10:0' + $k + ':00') }
}
$global:MOCK_SVC[101] = 'perpl-bridge'
# Цепочка 7 уровней: 207 -> ... -> 201(служба perpl-prefect).
for ($k = 0; $k -lt 7; $k++) {
    $p = 201 + $k
    $parent = $(if ($k -eq 0) { 0 } else { $p - 1 })
    $global:MOCK_PROC[$p] = @{ parent = $parent; created = ('2026-12-31T09:0' + $k + ':00') }
}
$global:MOCK_SVC[201] = 'perpl-prefect'
# Чужая цепочка 5 уровней без службы.
for ($k = 0; $k -lt 5; $k++) {
    $p = 401 + $k
    $parent = $(if ($k -eq 0) { 0 } else { $p - 1 })
    $global:MOCK_PROC[$p] = @{ parent = $parent; created = ('2026-12-31T08:0' + $k + ':00') }
}
# Номер процесса переиспользован: родитель 504 создан позже ребёнка 505.
$global:MOCK_PROC[505] = @{ parent = 504; created = '2026-12-31T12:00:00' }
$global:MOCK_PROC[504] = @{ parent = 503; created = '2026-12-31T13:00:00' }
$global:MOCK_SVC[503] = 'perpl-bridge'
# Петля родительских ссылок: 601 -> 602 -> 601.
$global:MOCK_PROC[601] = @{ parent = 602; created = '2026-12-31T14:00:00' }
$global:MOCK_PROC[602] = @{ parent = 601; created = '2026-12-31T13:59:00' }
$map = Get-PerplServiceStepMap
$global:LEAF = 105
try { Assert-PerplPortFree -Port 8100 -What 'chain5' -OwnServices $map; Write-Output 'CHAIN5=no-throw' } catch { Write-Output ('CHAIN5=throw:' + $_.Exception.Message) }
$global:LEAF = 207
try { Assert-PerplPortFree -Port 4200 -What 'chain7' -OwnServices $map; Write-Output 'CHAIN7=no-throw' } catch { Write-Output ('CHAIN7=throw:' + $_.Exception.Message) }
$global:LEAF = 405
try { Assert-PerplPortFree -Port 8100 -What 'foreign' -OwnServices $map; Write-Output 'FOREIGN=no-throw' } catch { Write-Output ('FOREIGN=throw:' + $_.Exception.Message) }
$global:LEAF = 505
try { Assert-PerplPortFree -Port 8100 -What 'reused' -OwnServices $map; Write-Output 'REUSED=no-throw' } catch { Write-Output ('REUSED=throw:' + $_.Exception.Message) }
$global:LEAF = 601
try { Assert-PerplPortFree -Port 8100 -What 'cycle' -OwnServices $map; Write-Output 'CYCLE=no-throw' } catch { Write-Output ('CYCLE=throw:' + $_.Exception.Message) }
Remove-Item $root -Recurse -Force
"""


class TestChildProcessesAreNonInteractive(unittest.TestCase):
    """Дочерние процессы не должны ждать ввода: stdin им никто не подаёт.

    Класс дефекта secedit /overwrite показал разрыв «валидированный рецепт != код
    модуля»: проверялся отдельный диагностический скрипт, а вызов в модуле был
    написан иначе. Здесь пинятся сами строки вызовов в файлах продукта.
    """

    def test_bootstrap_installer_gets_non_interactive(self):
        # Start-Process не перенаправляет stdin: запрос ввода в дочернем
        # установщике ждал бы ответа до конца двухчасового WaitForExit.
        t = (ROOT / "installer" / "fok" / "bootstrap-fok.ps1").read_text(encoding="utf-8-sig")
        lines = [line for line in t.splitlines() if "$installArgs = @(" in line]
        self.assertEqual(len(lines), 1, "ожидалась одна сборка аргументов установщика")
        self.assertIn("'-NonInteractive'", lines[0], (
            "дочерний установщик может запросить ввод: " + lines[0].strip()
        ))

    def test_watchdog_check_child_gets_non_interactive(self):
        for name in ("90-acceptance.ps1", "10-watchdogs.ps1"):
            # Только разовые проверки -Check: командная строка постоянной службы
            # NSSM (-IntervalSeconds 60) пиннится соседним тестом ниже.
            calls = [
                line for line in module_text(name).splitlines()
                if "-Arguments ('-NoProfile" in line and "-Check'" in line
            ]
            self.assertTrue(calls, "в " + name + " нет дочернего вызова powershell")
            for line in calls:
                self.assertIn("-NoProfile -NonInteractive -ExecutionPolicy Bypass", line, (
                    "дочерний powershell без -NonInteractive может ждать ввода в " + name + ": " + line.strip()
                ))

    def test_watchdog_service_child_gets_non_interactive(self):
        # Постоянная служба сторожа: NSSM поднимает powershell с тем же риском —
        # stdin ему никто не подаёт. Отложенная находка архитектора из пакета
        # неинтерактивности (PR #79, коммит dad638e): в строке службы стояло
        # только -NoProfile, тогда как разовый проход -Check уже был с ключом.
        calls = [
            line for line in module_text("10-watchdogs.ps1").splitlines()
            if "-Arguments ('-NoProfile" in line and "IntervalSeconds 60" in line
        ]
        self.assertEqual(len(calls), 1, "ожидалась одна командная строка постоянной службы сторожа")
        self.assertIn("-NoProfile -NonInteractive -ExecutionPolicy Bypass", calls[0], (
            "служба сторожа без -NonInteractive может ждать ввода: " + calls[0].strip()
        ))

    def test_work_pool_create_carries_the_native_no_prompt_flag(self):
        # Штатный неинтерактивный ключ prefect: --prompt/--no-prompt в разделе
        # Session Parameters, проверено на закреплённой версии 3.9.8.
        calls = [line for line in module_text("08-prefect.ps1").splitlines() if "work-pool create" in line]
        self.assertEqual(len(calls), 1, "ожидался один вызов создания work pool")
        self.assertIn("('--no-prompt work-pool create --type process '", calls[0], (
            "создание work pool без --no-prompt может запросить ввод: " + calls[0].strip()
        ))


class TestBatchLogonRightSidMatchingLive(unittest.TestCase):
    """Сверка права SeBatchLogonRight по SID, а не по строке (красный №3 этапа 4).

    Живой FOK 31.12.2026: secedit /export пишет ЛОКАЛЬНУЮ учётку в SeBatchLogonRight
    именем (`SeBatchLogonRight = perpl_probe,*S-1-5-32-544`), а сверка искала строку
    $Sid или *$Sid, права не находила и валила установку ответом «право не выдано».
    Право при этом выдавалось: после удаления учётки имя перестаёт разрешаться, и
    выгрузка показывает *SID. Тот же класс дефекта был в снятии права и в проверке
    приёмки 8.2, которая отказывала подготовкой пробы при выданном праве.

    Прогон живой: функции берутся из файлов как есть, подменяются только внешние
    средства — secedit (выгрузка и применение политики), локальный SAM и регистрация
    отката. NTAccount на POSIX не поддерживается («Windows Principal functionality
    is not supported on this platform»), поэтому имя разрешается через локальный SAM,
    как на узле; подмена Get-LocalUser повторяет ответ windows с SID учётки.
    """

    SID = "S-1-5-21-1111111111-2222222222-3333333333-1001"
    NAME = "perpl_svc"
    ACCOUNTS = ((COMMON, "function ConvertTo-PerplRightSid {", "\nfunction Set-PerplServiceLogonRight {"),
                (MODULES / "01-accounts.ps1", "function Set-PerplBatchLogonRight {", "\nInvoke-PerplStep -Name 'accounts'"))
    SHARED = (COMMON, "function ConvertTo-PerplRightSid {", "\nfunction Set-PerplServiceLogonRight {")
    UNINSTALL_SPEC = (SHARED,
                      (UNINSTALL, "function Remove-PerplBatchLogonRight {", "\nif (-not $KeepAccounts) {"))
    ACCEPTANCE = (SHARED,
                  (MODULES / "91-acceptance-82.ps1", "    function Test-Perpl82BatchLogonRight {",
                   "    # Запуск процесса от служебной учётки"))

    HARNESS = """param([string]$Script, [string]$Target, [string]$Sid, [string]$Mode, [string]$Entries, [string]$ResolveName, [string]$ResolveSid, [switch]$HideAfterConfigure)
$global:Root = Join-Path ([IO.Path]::GetTempPath()) ('perpl-sid-' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path (Join-Path $global:Root 'System32') -Force
$env:SystemRoot = $global:Root
$env:TEMP = $global:Root
$global:Policy = "[Privilege Rights]`r`nSeBatchLogonRight = " + $Entries + "`r`n"
$global:Exports = 0
$global:Configures = 0
$global:Configured = $false
$global:Rollbacks = 0
function global:Get-LocalUser { param([string]$Name, $ErrorAction)
    if ($ResolveName -and $Name -eq $ResolveName -and $ResolveSid) {
        return [pscustomobject]@{ Name = $Name; SID = [pscustomobject]@{ Value = $ResolveSid } } }
    return $null }
function global:Register-PerplRollback { param($Undo, $UndoArgs) $global:Rollbacks++ }
function global:Invoke-PerplProcess { param($FilePath, $Arguments, $WorkingDirectory, $TimeoutSec)
    $path = [regex]::Match([string]$Arguments, '/cfg "([^"]+)"').Groups[1].Value
    if ([string]$Arguments -like '*/export*') {
        $global:Exports++
        $text = $global:Policy
        if ($HideAfterConfigure -and $global:Configured) { $text = "[Privilege Rights]`r`nSeBatchLogonRight = *S-1-5-32-544`r`n" }
        [IO.File]::WriteAllText($path, $text, [Text.Encoding]::Unicode)
        return }
    if ([string]$Arguments -like '*/configure*') {
        $global:Configures++
        $applied = [IO.File]::ReadAllText($path, [Text.Encoding]::Unicode)
        if ($ResolveName) { $applied = $applied.Replace('*' + $Sid, $ResolveName) }
        $global:Policy = $applied
        $global:Configured = $true } }
. $Script
try {
    if ($Target -eq 'Set-PerplBatchLogonRight') {
        $r = Set-PerplBatchLogonRight -Sid $Sid -Mode $Mode
        "RESULT=$($r.result)"
        "ENTRIES=$($r.entries)" }
    elseif ($Target -eq 'Remove-PerplBatchLogonRight') { "RESULT=$(Remove-PerplBatchLogonRight -Sid $Sid)" }
    elseif ($Target -eq 'Test-Perpl82BatchLogonRight') { "RESULT=$(Test-Perpl82BatchLogonRight -Sid $Sid)" }
    else { "RESULT=unknown-target" }
} catch { "THROW=$($_.Exception.Message)" }
"CONFIGURES=$global:Configures"
"EXPORTS=$global:Exports"
"ROLLBACKS=$global:Rollbacks"
"POLICY=" + (($global:Policy -replace "`r`n", "|") -replace "`n", "|")
"""

    def segment(self, spec) -> str:
        # Спецификация — одна часть (файл, начало, конец) или несколько: общая сверка
        # записи права по SID живёт в common.psm1, а проверяемая функция — в модуле,
        # поэтому прогон собирает их вместе так же, как установщик импортом common.
        parts = spec if isinstance(spec[0], tuple) else (spec,)
        out = ""
        for path, start, end in parts:
            text = path.read_text(encoding="utf-8-sig")
            self.assertIn(start, text, "в файле нет сверки по SID: " + path.name)
            self.assertIn(end, text)
            out += text[text.index(start):text.index(end)]
        return out

    def run_target(self, target: str, spec, entries: str, mode: str = "", hide: bool = False) -> str:
        import shutil
        import subprocess
        import tempfile

        pwsh = _pwsh()
        if pwsh is None:
            self.skipTest("pwsh недоступен: сверка права живьём не проверяется")
        tmp = Path(tempfile.mkdtemp(prefix="perpl-sid-"))
        self.addCleanup(lambda: shutil.rmtree(tmp, ignore_errors=True))
        script = tmp / "functions.ps1"
        script.write_text(self.segment(spec), encoding="utf-8")
        harness = tmp / "harness.ps1"
        harness.write_text(self.HARNESS, encoding="ascii")
        argv = [pwsh, "-NoProfile", "-File", str(harness), "-Script", str(script), "-Target", target,
                "-Sid", self.SID, "-Entries", entries, "-ResolveName", self.NAME, "-ResolveSid", self.SID]
        if mode:
            argv += ["-Mode", mode]
        if hide:
            argv.append("-HideAfterConfigure")
        proc = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
        return proc.stdout + proc.stderr

    def policy(self, out: str) -> str:
        return out.split("POLICY=")[1].strip()

    def test_add_grants_when_the_control_export_shows_the_account_by_name(self):
        # Красный №3: secedit принимает *SID, а в контрольной выгрузке показывает
        # локальную учётку именем. Сверка по строке такого права не находила и валила
        # установку «право не выдано», хотя право выдано.
        out = self.run_target("Set-PerplBatchLogonRight", self.ACCOUNTS,
                              "*S-1-5-32-544", mode="add")
        self.assertIn("RESULT=added", out, out)
        self.assertNotIn("THROW=", out, out)
        self.assertIn("ROLLBACKS=1", out, "выданное право обязано попасть в откат: " + out)
        policy = self.policy(out)
        self.assertIn(self.NAME, policy, "контрольная выгрузка узла показывает право именем учётки: " + policy)
        self.assertIn("CONFIGURES=1", out, out)

    def test_second_add_with_a_named_entry_is_already_present(self):
        out = self.run_target("Set-PerplBatchLogonRight", self.ACCOUNTS, self.NAME, mode="add")
        self.assertIn("RESULT=already-present", out, out)
        self.assertIn("CONFIGURES=0", out, out)
        self.assertIn("ROLLBACKS=0", out, "на уже стоявшее право откат не регистрируется: " + out)
        self.assertNotIn("*" + self.SID, self.policy(out), "дубль записи не дописывается")

    def test_remove_takes_the_named_entry_out_of_the_policy(self):
        out = self.run_target("Set-PerplBatchLogonRight", self.ACCOUNTS,
                              self.NAME + ",*S-1-5-32-544", mode="remove")
        self.assertIn("RESULT=removed", out, out)
        policy = self.policy(out)
        self.assertNotIn(self.NAME, policy, "запись именем обязана уйти из политики: " + policy)
        self.assertIn("*S-1-5-32-544", policy, "чужое право снятие не уносит: " + policy)

    def test_failed_control_check_still_registers_the_rollback(self):
        # Красный №3: throw контрольной проверки оставлял выданное право на узле.
        out = self.run_target("Set-PerplBatchLogonRight", self.ACCOUNTS,
                              "*S-1-5-32-544", mode="add", hide=True)
        self.assertIn("THROW=", out, out)
        self.assertIn("не выдано", out, out)
        self.assertIn("ROLLBACKS=1", out, "откат обязан быть зарегистрирован до контрольной проверки: " + out)

    def test_uninstall_removes_a_named_entry(self):
        out = self.run_target("Remove-PerplBatchLogonRight", self.UNINSTALL_SPEC,
                              self.NAME + ",*S-1-5-32-544")
        self.assertIn("RESULT=removed", out, out)
        policy = self.policy(out)
        self.assertNotIn(self.NAME, policy, "снятие обязано убрать запись именем: " + policy)
        self.assertIn("*S-1-5-32-544", policy, "чужое право снятие не уносит: " + policy)

    def test_acceptance_check_accepts_a_named_entry(self):
        # Приёмка 8.2 отказывала подготовкой пробы при выданном праве (строка 155).
        out = self.run_target("Test-Perpl82BatchLogonRight", self.ACCEPTANCE,
                              self.NAME + ",*S-1-5-32-544")
        self.assertIn("RESULT=True", out, out)

    def test_every_place_resolves_the_entry_through_the_local_sam_first(self):
        # Общая сверка записи права по SID живёт в common.psm1: модуль 01, снятие
        # установки и приёмка 8.2 зовут её как общую и своих копий не держат.
        shared = COMMON.read_text(encoding="utf-8-sig")
        self.assertIn("function ConvertTo-PerplRightSid {", shared, "нет общей сверки записи права по SID")
        head = shared[shared.index("function ConvertTo-PerplRightSid {"):][:2500]
        local_sam = head.index("Get-LocalUser -Name $text")
        translate = head.index("[System.Security.Principal.NTAccount]::new($text)")
        self.assertLess(local_sam, translate,
                        "имя обязано разрешаться сначала через локальный SAM: common.psm1")
        accounts = (MODULES / "01-accounts.ps1").read_text(encoding="utf-8-sig")
        self.assertNotIn("function ConvertTo-PerplRightSid {", accounts,
                         "копия общей сверки права вернулась в модуль 01")
        # Сверка записи права по SID теперь одна и живёт в общем цикле правки политики:
        # у трёх точек её нет, они зовут общий цикл, а сверка записи — в common.psm1.
        for needle in ("ConvertTo-PerplRightSid -Entry", "-contains $Sid", "/areas USER_RIGHTS"):
            for path in (MODULES / "01-accounts.ps1", UNINSTALL, MODULES / "91-acceptance-82.ps1"):
                text = path.read_text(encoding="utf-8-sig")
                self.assertNotIn(needle, text, "своя сверка записи или свой цикл права вернулись: "
                                 + path.name + " " + needle)
        for path in (MODULES / "01-accounts.ps1", UNINSTALL, MODULES / "91-acceptance-82.ps1"):
            text = path.read_text(encoding="utf-8-sig")
            self.assertNotIn("function ConvertTo-PerplRightSid {", text,
                             "копия общей сверки права вернулась: " + path.name)
            self.assertIn("Invoke-PerplUserRightPolicy", text,
                          "точка не зовёт общий цикл права: " + path.name)
        self.assertGreaterEqual(shared.count("ConvertTo-PerplRightSid -Entry"), 3,
                                "сверка записи права по SID потерялась из общего цикла")

    def test_the_sid_entry_conversion_is_defined_once_in_the_package(self):
        # D45: повторяющийся блок снят в общий помощник. Сверка записи права по SID
        # определена один раз — в common.psm1, — а снятие установки и приёмка 8.2
        # зовут её как общую: две копии уже расходились однажды.
        root = ROOT / "installer" / "fok"
        files = sorted(list(root.rglob("*.ps1")) + list(root.rglob("*.psm1")))
        self.assertGreater(len(files), 10, "не найдены файлы установщика для сверки")
        defined = [path.name for path in files
                   if "function ConvertTo-PerplRightSid {" in path.read_text(encoding="utf-8-sig")]
        self.assertEqual(defined, ["common.psm1"],
                         "сверка записи права по SID обязана быть определена один раз: "
                         + ", ".join(defined))


class TestUserRightPolicyCycleShared(unittest.TestCase):
    """Цикл правки политики узла через secedit — один общий помощник (D46).

    Цикл «выгрузка политики, правка строки права, применение, контрольная выгрузка»
    лежал четырьмя реализациями: Set-PerplBatchLogonRight модуля 01,
    Set-PerplServiceLogonRight в common.psm1, Remove-PerplBatchLogonRight снятия
    установки и чтение политики в Test-Perpl82BatchLogonRight приёмки 8.2. Копии
    расходились: снятие не умело дописывать отсутствующую строку права, приёмка
    считала неудачную выгрузку отсутствием права, снятие возвращало строку вместо
    хэша. Теперь цикл один — Invoke-PerplUserRightPolicy в common.psm1, — и
    параметризован именем права и режимом; точки вызова держат только свои ответы.
    """

    CYCLE = "function Invoke-PerplUserRightPolicy {"
    # Спецификация точки: файл, начало функции, конец её тела, обязательный вызов
    # общего помощника. Тело цикла в точке не остаётся: иначе копии разойдутся снова.
    SITES = (
        (MODULES / "01-accounts.ps1", "function Set-PerplBatchLogonRight {",
         "\nInvoke-PerplStep -Name 'accounts'",
         "Invoke-PerplUserRightPolicy -Right 'SeBatchLogonRight' -Sid $Sid -Mode $Mode"),
        (COMMON, "function Set-PerplServiceLogonRight {", "\nfunction Remove-PerplAclSid {",
         "Invoke-PerplUserRightPolicy -Right 'SeServiceLogonRight' -Sid $Sid -Mode $Mode"),
        (UNINSTALL, "function Remove-PerplBatchLogonRight {", "\nif (-not $KeepAccounts) {",
         "Invoke-PerplUserRightPolicy -Right 'SeBatchLogonRight' -Sid $Sid -Mode remove"),
        (MODULES / "91-acceptance-82.ps1", "    function Test-Perpl82BatchLogonRight {",
         "    # Запуск процесса от служебной учётки",
         "Invoke-PerplUserRightPolicy -Right 'SeBatchLogonRight' -Sid $Sid -Mode read"),
    )

    def package_files(self):
        root = ROOT / "installer" / "fok"
        return sorted(list(root.rglob("*.ps1")) + list(root.rglob("*.psm1")))

    def site_body(self, path, start, end) -> str:
        text = path.read_text(encoding="utf-8-sig")
        self.assertIn(start, text, "в файле нет точки правки права: " + path.name)
        self.assertIn(end, text, "не найден конец тела точки правки права: " + path.name)
        return text[text.index(start):text.index(end)]

    def cycle_block(self) -> str:
        text = COMMON.read_text(encoding="utf-8-sig")
        self.assertIn(self.CYCLE, text, "в common.psm1 нет общего помощника правки политики")
        return text[text.index(self.CYCLE):].split("\nfunction ", 1)[0]

    def test_the_cycle_is_defined_once_in_the_package(self):
        files = self.package_files()
        self.assertGreater(len(files), 10, "не найдены файлы установщика для сверки")
        defined = [path.name for path in files
                   if self.CYCLE in path.read_text(encoding="utf-8-sig")]
        self.assertEqual(defined, ["common.psm1"],
                         "правка политики через secedit обязана быть определена один раз: "
                         + ", ".join(defined))
        # Применение политики осталось одно на пакет: четыре копии цикла означали
        # четыре вызова secedit /configure и четыре рецепта применения.
        configured = sum(path.read_text(encoding="utf-8-sig").count("/configure /db")
                         for path in files)
        self.assertEqual(configured, 1, "вызовов применения политики должно быть ровно один")
        exported = sum(path.read_text(encoding="utf-8-sig").count("/export /cfg")
                       for path in files)
        self.assertEqual(exported, 2,
                         "выгрузок политики должно быть ровно две: начальная и контрольная")

    def test_every_site_calls_the_shared_cycle_and_keeps_no_copy(self):
        for path, start, end, call in self.SITES:
            body = self.site_body(path, start, end)
            self.assertIn(call, body,
                          "точка правки права не зовёт общий помощник: " + path.name)
            self.assertNotIn("/configure", body,
                             "в точке осталась своя копия применения политики: " + path.name)
            self.assertNotIn("/export /cfg", body,
                             "в точке осталась своя копия выгрузки политики: " + path.name)
            self.assertNotIn("/areas USER_RIGHTS", body,
                             "в точке остался свой вызов secedit: " + path.name)

    def test_the_cycle_is_parameterised_by_the_right_name(self):
        block = self.cycle_block()
        # Имя права приходит аргументом: иначе четыре права снова потребуют четырёх
        # копий, и разойдутся они так же, как разошлись сверки записи права.
        self.assertIn(r"'^\s*' + $Right + '\s*='", block,
                      "строка права ищется не по переданному имени: " + block[:200])
        self.assertIn("$Right + ' = '", block, "строка права пишется не по переданному имени")
        self.assertIn("'право ' + $Right", block, "сообщение об отказе не называет право")
        self.assertNotIn("'SeBatchLogonRight'", block,
                         "общий помощник зашит на право модуля 01: это снова копия")
        self.assertNotIn("'SeServiceLogonRight'", block,
                         "общий помощник зашит на право службы: это снова копия")

    def test_the_control_export_still_decides_the_outcome(self):
        block = self.cycle_block()
        self.assertIn("/areas USER_RIGHTS /quiet", block,
                      "применение политики без /quiet ждёт ответа в неинтерактивном запуске")
        self.assertNotIn("/overwrite", block,
                         "применение политики с /overwrite спрашивает подтверждение перезаписи базы")
        self.assertIn("# Контрольная выгрузка: она и только она решает", block,
                      "контрольная выгрузка перестала быть доказательством применения")
        self.assertIn("не выдано: контрольная выгрузка его не содержит", block)
        self.assertIn("не снято: контрольная выгрузка его содержит", block)
        # Порядок тот же, что был в копиях: применение, откат, контрольная выгрузка.
        self.assertLess(block.index("/configure /db"), block.index("Register-PerplRollback"),
                        "откат регистрируется до применения политики")
        self.assertLess(block.index("Register-PerplRollback"),
                        block.index("# Контрольная выгрузка: она и только она решает"),
                        "откат регистрируется после контрольной проверки: выданное право её переживёт")

    def test_the_read_mode_answers_before_any_rewrite(self):
        # Чтение политики приёмкой 8.2 политику не меняет: ответ по состоянию строки
        # уходит до применения, иначе проверка права переписывала бы политику узла.
        block = self.cycle_block()
        self.assertIn("if ($Mode -eq 'read')", block, "у общего помощника нет режима чтения")
        self.assertLess(block.index("if ($Mode -eq 'read')"), block.index("/configure /db"),
                        "режим чтения доходит до применения политики: проверка меняла бы политику")
        # Неудачная выгрузка в режиме чтения — это отсутствие права, а не отказ шага:
        # так приёмка 8.2 отказывала подготовкой пробы, а не падала на выгрузке.
        self.assertIn("if ($Mode -eq 'read') { return @{ result = 'absent'; entries = 0 } }", block,
                      "неудачная выгрузка в режиме чтения валит проверку права")


class TestUserRightPolicyCycleLive(unittest.TestCase):
    """Живой прогон общего помощника правки политики на подставном secedit.

    secedit подменён: выгрузка отдаёт INF-текст политики с двумя правами, применение
    берёт правку из файла, локальный SAM и регистрация отката подменены. Проверяется
    то, что копии делали по-разному: правка касается только своего права, чтение не
    переписывает политику, отсутствующее право не применяется.
    """

    SID = "S-1-5-21-1212121212-3434343434-5656565656-1060"
    NAME = "perpl_svc"
    START = "function ConvertTo-PerplRightSid {"
    END = "\nfunction Set-PerplServiceLogonRight {"

    HARNESS = """param([string]$Script, [string]$Right, [string]$Sid, [string]$Mode, [string]$Batch, [string]$Service, [string]$Account, [switch]$FailExport, [switch]$FailConfigure, [switch]$FailControl)
$global:Root = Join-Path ([IO.Path]::GetTempPath()) ('perpl-cycle-' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path (Join-Path $global:Root 'System32') -Force
$env:SystemRoot = $global:Root
$env:TEMP = $global:Root
$global:AccountSid = $Sid
$global:AccountName = $Account
$lines = @('[Privilege Rights]')
if ($Batch -ne 'MISSING') { $lines += ('SeBatchLogonRight = ' + $Batch) }
if ($Service -ne 'MISSING') { $lines += ('SeServiceLogonRight = ' + $Service) }
$global:Policy = ($lines -join "`r`n") + "`r`n"
$global:Configures = 0
$global:Rollbacks = 0
$global:Exports = 0
function global:Get-LocalUser { param([string]$Name, $ErrorAction)
    if ($Name -eq $global:AccountName) {
        return [pscustomobject]@{ Name = $Name; SID = [pscustomobject]@{ Value = $global:AccountSid } } }
    return $null }
function global:Register-PerplRollback { param($Undo, $UndoArgs) $global:Rollbacks++ }
function global:Invoke-PerplProcess { param($FilePath, $Arguments, $WorkingDirectory, $TimeoutSec)
    $path = [regex]::Match([string]$Arguments, '/cfg "([^"]+)"').Groups[1].Value
    if ([string]$Arguments -like '*/export*') {
        $global:Exports++
        if ($FailExport) { return }
        if ($FailControl -and $global:Exports -eq 2) { throw 'control export failed: timeout' }
        [IO.File]::WriteAllText($path, $global:Policy, [Text.Encoding]::Unicode)
        return }
    if ([string]$Arguments -like '*/configure*') {
        $global:Configures++
        if ($FailConfigure) { throw 'configure failed: access denied' }
        $global:Policy = [IO.File]::ReadAllText($path, [Text.Encoding]::Unicode) } }
. $Script
try {
    $r = Invoke-PerplUserRightPolicy -Right $Right -Sid $Sid -Mode $Mode
    "RESULT=$($r.result)"
    "ENTRIES=$($r.entries)" } catch { "THROW=$($_.Exception.Message)" }
"CONFIGURES=$global:Configures"
"ROLLBACKS=$global:Rollbacks"
"EXPORTS=$global:Exports"
"POLICY=" + (($global:Policy -replace "`r`n", "|") -replace "`n", "|")
"""

    def segment(self) -> str:
        text = COMMON.read_text(encoding="utf-8-sig")
        self.assertIn(self.START, text, "в common.psm1 нет сверки записи права по SID")
        self.assertIn(self.END, text)
        return text[text.index(self.START):text.index(self.END)]

    def run_cycle(self, right: str, mode: str, batch: str, service: str,
                  fail_export: bool = False, fail_configure: bool = False,
                  fail_control: bool = False) -> str:
        import shutil
        import subprocess
        import tempfile

        pwsh = _pwsh()
        if pwsh is None:
            self.skipTest("pwsh недоступен: правка политики живьём не проверяется")
        tmp = Path(tempfile.mkdtemp(prefix="perpl-cycle-"))
        self.addCleanup(lambda: shutil.rmtree(tmp, ignore_errors=True))
        script = tmp / "functions.ps1"
        script.write_text(self.segment(), encoding="utf-8")
        harness = tmp / "harness.ps1"
        harness.write_text(self.HARNESS, encoding="ascii")
        argv = [pwsh, "-NoProfile", "-File", str(harness), "-Script", str(script),
                "-Right", right, "-Sid", self.SID, "-Mode", mode,
                "-Batch", batch, "-Service", service, "-Account", self.NAME]
        if fail_export:
            argv.append("-FailExport")
        if fail_configure:
            argv.append("-FailConfigure")
        if fail_control:
            argv.append("-FailControl")
        proc = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=120, check=False)
        return proc.stdout + proc.stderr

    def policy(self, out: str) -> str:
        self.assertIn("POLICY=", out, out)
        return out.split("POLICY=")[1].strip()

    def test_granting_one_right_leaves_the_other_right_alone(self):
        # Копия, зашитая на своё право, чужую строку не трогала; помощник обязан
        # повторять это по переданному имени права, а не по зашитому.
        out = self.run_cycle("SeBatchLogonRight", "add", "*S-1-5-32-544", self.NAME)
        self.assertIn("RESULT=added", out, out)
        policy = self.policy(out)
        self.assertIn("SeBatchLogonRight = *S-1-5-32-544,*" + self.SID, policy, policy)
        self.assertIn("SeServiceLogonRight = " + self.NAME, policy,
                      "выдача одного права переписала другое: " + policy)
        self.assertIn("CONFIGURES=1", out, out)

    def test_the_same_cycle_serves_the_service_right_by_its_name(self):
        out = self.run_cycle("SeServiceLogonRight", "add", self.NAME, "*S-1-5-32-544")
        self.assertIn("RESULT=added", out, out)
        policy = self.policy(out)
        self.assertIn("SeServiceLogonRight = *S-1-5-32-544,*" + self.SID, policy, policy)
        self.assertIn("SeBatchLogonRight = " + self.NAME,
                      "выдача права службы переписала право пакетного задания: " + policy)
        self.assertIn("ROLLBACKS=1", out, "выданное право не попало в откат: " + out)

    def test_a_right_that_is_already_there_is_left_alone(self):
        out = self.run_cycle("SeBatchLogonRight", "add", self.NAME, "*S-1-5-32-544")
        self.assertIn("RESULT=already-present", out,
                      "имя учётки в политике не узнано по SID: " + out)
        self.assertIn("CONFIGURES=0", out, out)
        self.assertIn("ROLLBACKS=0", out, "на стоявшее право зарегистрирован откат: " + out)

    def test_a_missing_line_of_the_right_is_written_into_the_privilege_section(self):
        # Строки права нет вовсе: она дописывается в раздел [Privilege Rights], иначе
        # secedit её не прочитает и право не применится.
        out = self.run_cycle("SeBatchLogonRight", "add", "MISSING", self.NAME)
        self.assertIn("RESULT=added", out, out)
        policy = self.policy(out)
        self.assertIn("[Privilege Rights]|SeBatchLogonRight = *" + self.SID
                      + "|SeServiceLogonRight = " + self.NAME, policy,
                      "строка права не встала в раздел прав: " + policy)

    def test_reading_the_policy_never_rewrites_it(self):
        out = self.run_cycle("SeBatchLogonRight", "read", "*" + self.SID, self.NAME)
        self.assertIn("RESULT=present", out, out)
        self.assertIn("CONFIGURES=0", out, "режим чтения переписал политику узла: " + out)

    def test_reading_an_absent_right_is_not_an_error(self):
        out = self.run_cycle("SeBatchLogonRight", "read", "*S-1-5-32-544", self.NAME)
        self.assertIn("RESULT=absent", out, out)
        self.assertNotIn("THROW=", out, "отсутствие права в режиме чтения принято за отказ: " + out)

    def test_an_unreadable_policy_counts_as_absence_for_the_read_mode(self):
        # Приёмка 8.2 на неудачной выгрузке считала право отсутствующим и не шла
        # дальше; отказ шага на выгрузке был бы другим поведением.
        out = self.run_cycle("SeBatchLogonRight", "read", "*" + self.SID, self.NAME,
                             fail_export=True)
        self.assertIn("RESULT=absent", out, out)
        self.assertNotIn("THROW=", out, "неудачная выгрузка в режиме чтения уронила проверку: " + out)
        self.assertIn("CONFIGURES=0", out, out)

    def test_the_reason_of_one_phase_does_not_leak_into_the_next(self):
        # Находка аудитора: причина отказа держалась одной переменной на все три
        # фазы secedit, и ошибка применения выдавала себя за причину контрольной
        # выгрузки. Отказ контрольной выгрузки обязан нести только свою причину.
        out = self.run_cycle("SeBatchLogonRight", "add", "*S-1-5-32-544", self.NAME,
                             fail_configure=True)
        throws = [ln for ln in out.splitlines() if ln.startswith("THROW=")]
        self.assertEqual(len(throws), 1, "право выдано при отказе применения: " + out[-600:])
        self.assertIn("контрольная выгрузка его не содержит", throws[0],
                      "смена поведения: контрольная выгрузка больше не решает: " + throws[0])
        self.assertNotIn("configure failed",
                         throws[0].split("контрольная выгрузка его не содержит", 1)[1],
                         "ошибка применения выдана за причину контрольной выгрузки: "
                         + throws[0])

    def test_an_empty_reason_leaves_no_tail_in_the_refusal(self):
        # Пустая причина давала в отказе хвост из точки и пробела без причины.
        out = self.run_cycle("SeBatchLogonRight", "add", "*S-1-5-32-544", self.NAME,
                             fail_export=True)
        throws = [ln for ln in out.splitlines() if ln.startswith("THROW=")]
        self.assertEqual(len(throws), 1, "невыгруженная политика прошла в правку: " + out[-600:])
        message = throws[0][len("THROW="):]
        self.assertTrue(message.endswith("политика не выгружена."),
                        "отказ без причины кончается не точкой: " + repr(message[-60:]))

    def test_a_failure_of_the_control_export_still_names_its_own_reason(self):
        # Обратная сторона: когда причина есть, она дописывается к отказу.
        out = self.run_cycle("SeBatchLogonRight", "add", "*S-1-5-32-544", self.NAME,
                             fail_configure=True, fail_control=True)
        throws = [ln for ln in out.splitlines() if ln.startswith("THROW=")]
        self.assertEqual(len(throws), 1, "отказ контрольной выгрузки не сработал: " + out[-600:])
        self.assertIn("control export failed: timeout", throws[0],
                      "причина контрольной выгрузки потеряна: " + throws[0])
        self.assertNotIn("configure failed", throws[0],
                         "ошибка применения выдана за причину контрольной выгрузки: "
                         + throws[0])

    def test_an_unreadable_policy_stops_the_write_modes(self):
        out = self.run_cycle("SeBatchLogonRight", "add", "*S-1-5-32-544", self.NAME,
                             fail_export=True)
        self.assertIn("THROW=", out, "невыгруженная политика принята за отсутствие права: " + out)
        self.assertIn("политика не выгружена", out, out)
        self.assertIn("CONFIGURES=0", out, out)


class TestNssmVersionProbe(unittest.TestCase):
    """NSSM 2.24 не знает подкоманды version (красный №5 этапа 4, попытка №4).

    Живой FOK 31.12.2026: bootstrap упал на modules\04-nssm.ps1 с exit=1, потому что
    оба вызова `nssm.exe version` ждали код 0, а NSSM 2.24 печатает баннер помощи в
    stderr и выходит с 1; версия в баннере («Version 2.24 64-bit»), stdout пуст.
    Живое наблюдение laptop_2: интерактивный nssm version ждёт нажатия клавиши, под
    Invoke-PerplProcess с закрытым stdin возвращает 1 — форма с явным ожидаемым кодом
    и сверкой версии по stderr устойчива в обоих мирах.
    """

    NSSM = MODULES / "04-nssm.ps1"
    ACCEPT = MODULES / "90-acceptance.ps1"

    def banner_body(self) -> str:
        t = COMMON.read_text(encoding="utf-8-sig")
        start = t.index("function Get-PerplNssmVersionBanner {")
        return t[start:t.index("\n}\n", start) + 3]

    def test_the_version_probe_lives_in_one_place(self):
        # Блокер аудита P4E 01.01.2027: приёмка 90 сверяла версию nssm общим
        # циклом — ожиданием кода 0 и чтением stdout, — поэтому «Приёмка 90
        # всегда красная на nssm». Рецепт зонда один на весь пакет.
        body = self.banner_body()
        self.assertIn("[Parameter(Mandatory=$true)][string]$NssmPath", body)
        self.assertIn("-Arguments 'version'", body)
        self.assertIn("-ExpectedExitCode 1", body, "зонд version без явного кода 1: NSSM 2.24 отвечает 1")
        self.assertIn("-OutputEncoding 'Unicode'", body, "баннер NSSM 2.24 приходит в UTF-16LE")
        # Ищем именно nssm-рецепт: у ngrok своя подкоманда version с кодом 0 и
        # stdout, её трогать нечего.
        owners = []
        for p in sorted((ROOT / "installer" / "fok").rglob("*.ps*")):
            txt = p.read_text(encoding="utf-8-sig")
            for line in txt.splitlines():
                if "-Arguments 'version'" in line and "-ExpectedExitCode 1" in line:
                    owners.append(p.name)
                    break
        self.assertEqual(owners, ["common.psm1"], "рецепт `nssm version` размножен по файлам: " + ", ".join(owners))

    def test_installer_step_calls_the_shared_probe_twice(self):
        t = self.NSSM.read_text(encoding="utf-8-sig")
        self.assertEqual(t.count("Get-PerplNssmVersionBanner -NssmPath"), 2,
                         "зондов version должно быть ровно два: skip-путь и свежая установка")
        self.assertNotIn("-Arguments 'version'", t, "у модуля 04 своя копия рецепта зонда")
        for line in t.splitlines():
            if "Get-PerplNssmVersionBanner" in line and not line.strip().startswith("#"):
                self.assertIn("-NssmPath", line, "зонд зовётся без пути nssm: " + line.strip())

    def test_version_is_read_from_the_stderr_banner(self):
        t = self.NSSM.read_text(encoding="utf-8-sig")
        self.assertIn("$r0.stderr -match ('Version ' + [regex]::Escape($e.version))", t,
                      "версия на skip-пути сверяется не по stderr-баннеру")
        self.assertIn("$r.stderr -notmatch ('Version ' + [regex]::Escape($e.version))", t,
                      "версия на пути свежей установки сверяется не по stderr-баннеру")
        self.assertNotIn("$r0.stdout -match", t, "stdout у NSSM 2.24 пуст: сверять по нему нечего")
        self.assertNotIn("$r.stdout -notmatch", t, "stdout у NSSM 2.24 пуст: сверять по нему нечего")
        self.assertIn("живой ответ $($r.stderr.Trim())", t,
                      "сообщение отказа обязано нести живой stderr")

    def test_acceptance_reads_the_nssm_version_by_the_same_probe(self):
        t = self.ACCEPT.read_text(encoding="utf-8-sig")
        # Строка nssm в перечне проверок помечена баннерной: общий путь цикла
        # ждёт код 0 и читает stdout, а NSSM 2.24 отвечает 1 и пишет в stderr.
        self.assertIn("entries.nssm.version; banner = $true }", t,
                      "проверка nssm в приёмке не помечена баннерной")
        self.assertIn("if ($c.banner) {", t)
        self.assertIn("Get-PerplNssmVersionBanner -NssmPath $c.exe", t)
        self.assertIn("$live = $r.stderr.Trim()", t, "баннер читается не из stderr")


class TestProcessOutputEncoding(unittest.TestCase):
    """Кодировка вывода дочернего процесса берётся строкой из белого списка.

    Красный №7 этапа 4, попытка №6 на П50: NSSM 2.24 печатает баннер помощи в
    stderr в UTF-16LE, .NET без явной кодировки декодирует поток однобайтовой,
    между символами идут нули и сверка «Version 2.24» по stderr не проходит.
    Set-PerplNssmEnvironment менял [Console]::OutputEncoding, но на
    System.Diagnostics.Process это не действует: кодировка задаётся на
    ProcessStartInfo. Параметр один на оба потока, другого потребителя нет,
    поэтому белый список — только Unicode.
    """

    def body(self) -> str:
        t = COMMON.read_text(encoding="utf-8-sig")
        start = t.index("function Invoke-PerplProcess {")
        return t[start:t.index("function Read-PerplManifest {")]

    def test_the_parameter_is_a_string(self):
        self.assertIn("[string]$OutputEncoding", self.body(),
                      "параметр кодировки не объявлен строкой: значение белого списка приходит строкой")

    def test_both_streams_get_the_encoding(self):
        body = self.body()
        self.assertIn("$psi.StandardOutputEncoding = $outputTextEncoding", body,
                      "кодировка не ставится на stdout дочернего процесса")
        self.assertIn("$psi.StandardErrorEncoding = $outputTextEncoding", body,
                      "кодировка не ставится на stderr дочернего процесса: баннер NSSM живёт там")

    def test_only_unicode_is_accepted(self):
        body = self.body()
        self.assertIn("'Unicode' { [System.Text.Encoding]::Unicode }", body,
                      "Unicode не разрешён белым списком или разрешён не тем объектом кодировки")
        self.assertIn(
            'default { throw "кодировка вывода не из белого списка: $OutputEncoding; допустимо: Unicode" }',
            body,
            "значение вне белого списка не отказывает: произвольная кодировка молча принята",
        )

    def test_the_encoding_is_set_only_when_asked(self):
        body = self.body()
        guard = "$PSBoundParameters.ContainsKey('OutputEncoding')"
        self.assertIn(guard, body, "кодировка ставится без проверки, что её вообще передали")
        self.assertLess(body.index(guard), body.index("$psi.StandardOutputEncoding"),
                        "кодировка ставится раньше проверки параметра")


class TestProcessOutputEncodingLive(unittest.TestCase):
    """Живой прогон чтения вывода дочернего процесса в UTF-16LE.

    Настоящий дочерний процесс пишет баннер в stderr в UTF-16LE — так делает
    NSSM 2.24. Через Invoke-PerplProcess с кодировкой из белого списка строка
    читается чисто и сравнение проходит, нулей в тексте нет; значение вне
    белого списка отказывает. Функция берётся из common.psm1 как есть.
    """

    HARNESS = r"""param([string]$Module, [string]$Py, [string]$Child)
$text = [IO.File]::ReadAllText($Module)
$start = $text.IndexOf('function Invoke-PerplProcess {')
$end = $text.IndexOf("`nfunction ", $start + 10)
if ($start -lt 0 -or $end -le $start) { Write-Host 'SEGMENT=MISSING'; exit 2 }
. ([scriptblock]::Create($text.Substring($start, $end - $start)))
Write-Host 'SEGMENT=OK'
$dir = Split-Path $Py
$r = Invoke-PerplProcess -FilePath $Py -Arguments ('"' + $Child + '"') -WorkingDirectory $dir -TimeoutSec 120 -OutputEncoding 'Unicode'
Write-Host ('EXIT=' + $r.exit)
Write-Host ('MATCH=' + [bool]($r.stderr -match 'Version 2\.24'))
Write-Host ('NULS=' + ([regex]::Matches($r.stderr, "`0").Count))
Write-Host ('TEXT=' + $r.stderr.Trim())
try {
    $null = Invoke-PerplProcess -FilePath $Py -Arguments ('"' + $Child + '"') -WorkingDirectory $dir -TimeoutSec 120 -OutputEncoding 'Ascii'
    Write-Host 'BAD=accepted'
} catch {
    Write-Host ('BAD=refused ' + $_.Exception.Message)
}
"""

    CHILD = (
        "import sys\n"
        "sys.stderr.buffer.write('Version 2.24 64-bit\\n'.encode('utf-16-le'))\n"
        "sys.stderr.buffer.flush()\n"
    )

    def test_utf16_stderr_is_read_cleanly_with_the_listed_encoding(self):
        import shutil
        import subprocess
        import sys
        import tempfile

        pwsh = _pwsh()
        if pwsh is None:
            self.skipTest("pwsh недоступен: живая проверка кодировки вывода не идёт")
        tmp = Path(tempfile.mkdtemp(prefix="perpl-output-encoding-"))
        self.addCleanup(lambda: shutil.rmtree(tmp, ignore_errors=True))
        child = tmp / "child.py"
        child.write_text(self.CHILD, encoding="ascii")
        harness = tmp / "output-encoding.ps1"
        harness.write_text(self.HARNESS, encoding="ascii")
        proc = subprocess.run(
            [pwsh, "-NoProfile", "-NonInteractive", "-File", str(harness),
             "-Module", str(COMMON), "-Py", sys.executable, "-Child", str(child)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300,
        )
        out = proc.stdout + proc.stderr
        self.assertIn("SEGMENT=OK", out, out)
        self.assertIn("EXIT=0", out, out)
        self.assertIn("MATCH=True", out,
                      "баннер в UTF-16LE не сматчился при кодировке из белого списка: " + out)
        self.assertIn("NULS=0", out,
                      "в прочитанном тексте остались нули: поток декодирован не той кодировкой: " + out)
        self.assertIn("TEXT=Version 2.24 64-bit", out,
                      "текст баннера прочитан не чисто: " + out)
        self.assertIn("BAD=refused", out,
                      "кодировка вне белого списка не отказала: " + out)
        self.assertIn("допустимо: Unicode", out, out)


class TestRollbackArgumentsAreSplattedThroughVariable(unittest.TestCase):
    """Откат получал весь массив ОДНИМ аргументом (общий корень обоих сбоев отката).

    Красный №5 этапа 4: rollback#3 (param($s) -Sid [string]) получил Object[] и упал
    на преобразовании в System.String, rollback#6 (Test-Path) получил массив с null
    и упал на NULL-пути. `& $entry.block @($entry.args)` — сплат ВЫРАЖЕНИЯ, он не
    разворачивает массив; сплат работает только по переменной.
    """

    def body(self) -> str:
        t = COMMON.read_text(encoding="utf-8-sig")
        start = t.index("function Invoke-PerplRollbackAll")
        return t[start:t.index("function Invoke-PerplStep")]

    def test_arguments_are_splatted_through_a_variable(self):
        body = self.body()
        self.assertIn("$undoArgs = [object[]]$entry.args", body,
                      "аргументы отката не приводятся к массиву в переменной")
        self.assertIn("& $entry.block @undoArgs", body, "блок отката не получает сплат по переменной")
        self.assertLess(body.index("$undoArgs = [object[]]$entry.args"), body.index("& $entry.block @undoArgs"),
                        "переменная сплата заводится после вызова блока")

    def test_the_expression_splat_is_not_used(self):
        body = self.body()
        self.assertNotIn("& $entry.block @($entry.args)", body,
                         "сплат выражения снова передаст весь массив одним аргументом")


class TestRollbackSplattingLive(unittest.TestCase):
    """Живой прогон отката в pwsh: аргументы приходят порознь, с типами и с null.

    Проверяются обе формы, которые сломались на красном №5: два аргумента с null
    (форма rollback#6 и guard в 03-node) и три аргумента (форма nssm remove).
    Функции берутся из common.psm1 как есть, подменяется только журнал: он пишет
    в файл, а файл в этом тесте значения не имеет.
    """

    HARNESS = """param([string]$Module)
$text = [IO.File]::ReadAllText($Module)
$start = $text.IndexOf('function Register-PerplRollback {')
$end = $text.IndexOf('function Invoke-PerplStep {')
if ($start -lt 0 -or $end -le $start) { Write-Host 'SEGMENT=MISSING'; exit 2 }
$script:RollbackStack = @()
$global:Journal = New-Object System.Collections.ArrayList
function global:Write-PerplJournal { param($Event, $Step, $Data) $null = $global:Journal.Add([string]$Step + ':' + [string]$Data.result) }
function global:Show([object]$v) { if ($null -eq $v) { return 'null' } return ([string]$v.GetType().Name + '|' + [string]$v) }
. ([scriptblock]::Create($text.Substring($start, $end - $start)))
$global:Seen = New-Object System.Collections.ArrayList
Register-PerplRollback -Undo { param($a, $b, $c) $null = $global:Seen.Add('THREE a=' + (Show $a) + ' b=' + (Show $b) + ' c=' + (Show $c)) } -UndoArgs @('one', 'two', 'three')
Register-PerplRollback -Undo { param($n, $k) $null = $global:Seen.Add('TWO n=' + (Show $n) + ' k=' + (Show $k) + ' guard=' + [bool]($n -and $n.k)) } -UndoArgs @($null, 'z')
Invoke-PerplRollbackAll
Write-Host 'SEGMENT=OK'
foreach ($s in $global:Seen) { Write-Host ('SEEN=' + $s) }
Write-Host ('JOURNAL=' + ($global:Journal -join ','))
Write-Host ('PENDING=' + (Get-PerplPendingRollbackCount))
"""

    def test_arguments_arrive_separately_with_their_types(self):
        import subprocess
        import tempfile

        pwsh = _pwsh()
        if pwsh is None:
            self.skipTest("pwsh недоступен: живая проверка сплата отката не идёт")
        tmp = Path(tempfile.mkdtemp(prefix="perpl-rollback-splat-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(tmp, ignore_errors=True))
        harness = tmp / "rollback-splat.ps1"
        harness.write_text(self.HARNESS, encoding="ascii")
        proc = subprocess.run(
            [pwsh, "-NoProfile", "-NonInteractive", "-File", str(harness), "-Module", str(COMMON)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180,
        )
        out = proc.stdout + proc.stderr
        self.assertIn("SEGMENT=OK", out, out)
        self.assertIn("SEEN=THREE a=String|one b=String|two c=String|three", out,
                      "три аргумента пришли не порознь или не строками: " + out)
        self.assertIn("SEEN=TWO n=null k=String|z guard=False", out,
                      "null не сохранился или второй аргумент пришёл не строкой: " + out)
        self.assertIn("JOURNAL=rollback#1:ok,rollback#0:ok", out,
                      "откаты шли не в обратном порядке или упали: " + out)
        self.assertIn("PENDING=0", out, out)
class TestPythonRegistryLeftover(unittest.TestCase):
    r"""Откат оставлял MSI-регистрацию Python, и следующая установка не работала.

    Красный №6 этапа 4, попытка №5 (FOK, 01.01.2027): bootstrap вышел с кодом 1 на
    modules\02-python.ps1 со строкой «python.exe не появился:
    C:\Perpl_onprem\releases\python\python.exe», шаг жил 8 секунд. Причина не в
    пакете: от П48 на узле остались MSI-регистрации Python 3.13.17 с InstallPath в
    нашем каталоге, откат снял только каталог, и бандл с /quiet увидел регистрацию
    и вернулся, не разложив файлы.

    Живые факты FOK 01.01.2027 (чистка узла, 00:27-00:31) для состояния
    «регистрации есть, файлов нет»: бандл с ключами установки возвращает 0 за
    секунду и файлов не раскладывает (Burn видит компоненты Present), /repair даёт
    1602, а файлы возвращает ремонт msiexec /fa по кодам продуктов в порядке core,
    exe, lib, dev, doc, tcltk, pip; python.exe появляется после ремонта
    exe-продукта, и только после этого проходит бандл /uninstall /quiet. Бандл
    лежит в Package Cache профиля учётки, а не только в ProgramData, и после
    снятия чистит свой кэш.
    """

    def test_rollback_removes_registration_before_the_directory(self):
        t = module_text("02-python.ps1")
        self.assertIn("Invoke-PerplPythonRegistryRemoval -PyDir $d -Version $v", t,
                      "откат python не снимает регистрацию: следующий запуск снова упрётся в /quiet")
        directory = t.index("Register-PerplRollback -Undo { param($d) if (Test-Path $d) { Remove-Item $d -Recurse -Force } } -UndoArgs @($pyDir)")
        registration = t.index("Register-PerplRollback -Undo { param($d, $v) $null = Invoke-PerplPythonRegistryRemoval")
        self.assertLess(directory, registration,
                        "снятие регистрации должно регистрироваться последним: откат идёт от последней записи к первой")

    def test_repair_and_uninstall_check_the_exit_code(self):
        t = module_text("02-python.ps1")
        self.assertEqual(t.count("-WorkingDirectory $WorkDir -TimeoutSec $Timeout -ExpectedExitCode 0"), 2,
                         "ремонт и деинсталляция обязаны проверять код возврата: сейчас проверок не две")

    def test_repair_goes_by_product_codes_and_bundle_stays_for_uninstall(self):
        t = module_text("02-python.ps1")
        self.assertIn("('/fa ' + $code + ' /qn')", t, "нет ремонта msiexec /fa: файлы после остатка не вернуть")
        self.assertIn("$Plan.bundle '/uninstall /quiet'", t, "нет снятия бандлом из Package Cache")
        self.assertIn("('/x ' + $code + ' /quiet /norestart')", t, "нет запасного пути msiexec /x по кодам продуктов")
        self.assertIn("после ремонта msiexec /fa python.exe не появился", t,
                      "после ремонта нет живой проверки python.exe: красный подменяется тишиной")

    def test_repair_order_puts_core_then_exe(self):
        t = module_text("02-python.ps1")
        self.assertIn("if ($n -match 'Core') { $rank = 0 } elseif ($n -match 'Exe') { $rank = 1 }", t,
                      "нет порядка ремонта core, затем exe: python.exe появится не тогда, когда ожидается")
        self.assertIn("Sort-Object -Property rank, index", t, "порядок ремонта не устойчив")

    def test_bundle_is_looked_up_in_profile_cache_too(self):
        t = module_text("02-python.ps1")
        bs = chr(92)
        self.assertIn("Join-Path $env:LOCALAPPDATA 'Package Cache'", t,
                      "бандл ищется только в ProgramData: на FOK он лежал в кэше профиля")
        self.assertIn("'C:" + bs + "ProgramData" + bs + "Package Cache'", t, "нет поиска в ProgramData")
        self.assertIn("'AppData" + bs + "Local" + bs + "Package Cache'", t, "нет поиска в кэшах профилей пользователей")

    def test_install_keys_come_from_one_place(self):
        t = module_text("02-python.ps1")
        self.assertIn("-Arguments (Get-PerplPythonInstallArguments -TargetDir $pyDir)", t,
                      "установка не берёт ключи из общего источника")
        self.assertEqual(t.count("Include_test=0 Include_launcher=0 PrependPath=0"), 1,
                         "ключи установки должны быть в одном месте")

    def test_preinstall_cleanup_is_wired_and_logged(self):
        t = module_text("02-python.ps1")
        self.assertIn("Clear-PerplPythonRegistryLeftover -PyDir $pyDir -Version ([string]$e.version)", t,
                      "остаток не снимается перед установкой")
        self.assertIn("-Step 'python.registry-leftover'", t, "случай остатка не пишется в журнал отдельной строкой")
        self.assertIn("reason = 'registration-without-python-exe'", t, "в записи журнала нет причины")


class TestPythonRegistryRemovalLive(unittest.TestCase):
    """Живой прогон снятия регистрации в pwsh: обе ветки и проверка кодов возврата.

    Реестр подменяется данными, вызов msiexec и бандла — записывающим раннером,
    корзины бандла — временными каталогами. Функции берутся из
    modules/02-python.ps1 как есть.
    """

    HARNESS = r"""param([string]$Module, [string]$Work)
$text = [IO.File]::ReadAllText($Module)
$start = $text.IndexOf('function Get-PerplPythonInstallArguments {')
$end = $text.IndexOf("Invoke-PerplStep -Name 'python'")
if ($start -lt 0 -or $end -le $start) { Write-Host 'SEGMENT=MISSING'; exit 2 }
$global:Journal = New-Object System.Collections.ArrayList
function global:Write-PerplJournal { param($Event, $Step, $Data) $null = $global:Journal.Add([string]$Event + '|' + [string]$Step + '|' + [string]$Data.reason + '|' + [string]$Data.method) }
. ([scriptblock]::Create($text.Substring($start, $end - $start)))
Write-Host 'SEGMENT=OK'
$root = 'C:\Perpl_onprem\releases\python'
Write-Host ('PATH_INSIDE=' + (Test-PerplPathInside -Path ($root + '\python.exe') -Root $root))
Write-Host ('PATH_SIBLING=' + (Test-PerplPathInside -Path ($root + '2') -Root $root))
Write-Host ('PATH_QUOTED=' + (Test-PerplPathInside -Path ('"' + $root + '\"') -Root $root))
Write-Host ('PATH_CASE=' + (Test-PerplPathInside -Path 'c:\PERPL_ONPREM\Releases\Python' -Root $root))
Write-Host ('PATH_OTHER=' + (Test-PerplPathInside -Path 'C:\Python313' -Root $root))
Write-Host ('PATH_SLASH=' + (Test-PerplPathInside -Path 'C:/Perpl_onprem/releases/python' -Root $root))
Write-Host ('ARGS=' + (Get-PerplPythonInstallArguments -TargetDir $root))
$coreCode = '{A785CE7C-0000-0000-0000-000000000001}'
$exeCode = '{7E8C62E5-0000-0000-0000-000000000002}'
$pipCode = '{0F113663-0000-0000-0000-000000000007}'
$entries = @(
    @{ kind = 'msi'; name = 'Python 3.13.17 Core'; code = $coreCode; install_path = $root },
    @{ kind = 'msi'; name = 'Python 3.13.17 Executable'; code = $exeCode; install_path = $root },
    @{ kind = 'core'; name = 'PythonCore 3.13'; code = ''; install_path = $root },
    @{ kind = 'msi'; name = 'pip'; code = $pipCode; install_path = $root }
)
Write-Host ('ORDER=' + ((Get-PerplPythonRepairOrder -Entries $entries) -join ','))
$cache = Join-Path $Work 'cache'
$cacheA = Join-Path $cache 'a'
$cacheB = Join-Path $cache 'b'
$null = New-Item -ItemType Directory -Path $cacheA -Force
$null = New-Item -ItemType Directory -Path $cacheB -Force
$null = Set-Content -Path (Join-Path $cacheA 'python-3.12.0-amd64.exe') -Value 'x'
$null = Set-Content -Path (Join-Path $cacheB 'python-3.13.17-amd64.exe') -Value 'x'
$planBundle = Get-PerplPythonUninstallPlan -Entries $entries -Version '3.13.17' -PackageCache $cache
Write-Host ('PLAN_BUNDLE=' + $planBundle.method + '|' + [IO.Path]::GetFileName($planBundle.bundle) + '|' + ($planBundle.codes -join ','))
$planMsi = Get-PerplPythonUninstallPlan -Entries $entries -Version '3.13.17' -PackageCache (Join-Path $Work 'nocache')
Write-Host ('PLAN_MSI=' + $planMsi.method + '|' + ($planMsi.codes -join ','))
$profile = Join-Path $Work 'profile'
$profileCache = Join-Path $profile 'Package Cache'
$null = New-Item -ItemType Directory -Path $profileCache -Force
$null = Set-Content -Path (Join-Path $profileCache 'python-3.13.17-amd64.exe') -Value 'x'
$savedLocal = $env:LOCALAPPDATA
$env:LOCALAPPDATA = $profile
$planProfile = Get-PerplPythonUninstallPlan -Entries $entries -Version '3.13.17'
if ($null -eq $savedLocal) { Remove-Item Env:LOCALAPPDATA -ErrorAction SilentlyContinue } else { $env:LOCALAPPDATA = $savedLocal }
Write-Host ('PLAN_PROFILE=' + $planProfile.method + '|' + [IO.Path]::GetFileName($planProfile.bundle))
$global:Calls = New-Object System.Collections.ArrayList
$global:MakeExe = $true
$global:ExeCode = $exeCode
$runner = { param($f, $a, $w, $t) $null = $global:Calls.Add([string]$a); if ($global:MakeExe -and ([string]$a).Contains('/fa ' + $global:ExeCode + ' ')) { Set-Content -Path (Join-Path $w 'python.exe') -Value 'x' }; return @{ exit = 0 } }
$present = Join-Path $Work 'present'
$null = New-Item -ItemType Directory -Path $present -Force
$null = Set-Content -Path (Join-Path $present 'python.exe') -Value 'x'
$absent = Join-Path $Work 'absent'
$null = New-Item -ItemType Directory -Path $absent -Force
$fresh = Join-Path $Work 'fresh'
$null = New-Item -ItemType Directory -Path $fresh -Force
$global:Calls.Clear()
$stepsPresent = Invoke-PerplPythonRegistryRemoval -PyDir $present -Version '3.13.17' -Registrations $entries -Runner $runner -PackageCache $cache
Write-Host ('PRESENT=' + (@($stepsPresent).Count) + '|' + (@($global:Calls).Count) + '|' + ($global:Calls -join ' || '))
$global:Calls.Clear()
$stepsNoBundle = Invoke-PerplPythonRegistryRemoval -PyDir $present -Version '3.13.17' -Registrations $entries -Runner $runner -PackageCache (Join-Path $Work 'nocache')
Write-Host ('PRESENT_NOBUNDLE=' + (@($stepsNoBundle).Count) + '|' + (@($global:Calls).Count) + '|' + ($global:Calls -join ' || '))
$global:Calls.Clear()
$global:MakeExe = $true
$stepsAbsent = Invoke-PerplPythonRegistryRemoval -PyDir $absent -Version '3.13.17' -Registrations $entries -Runner $runner -PackageCache $cache
Write-Host ('ABSENT_STEPS=' + (@($stepsAbsent).Count) + '|' + ($stepsAbsent -join ','))
Write-Host ('ABSENT_CALLS=' + (@($global:Calls).Count) + '|' + ($global:Calls -join ' || '))
$global:MakeExe = $false
$noExe = 'NO-THROW'
try { $null = Invoke-PerplPythonRegistryRemoval -PyDir $fresh -Version '3.13.17' -Registrations $entries -Runner $runner -PackageCache $cache } catch { $noExe = $_.Exception.Message }
Write-Host ('NO_EXE=' + $noExe)
$bad = { param($f, $a, $w, $t) throw 'boom from runner' }
$red = 'NO-THROW'
try { $null = Invoke-PerplPythonRegistryRemoval -PyDir $absent -Version '3.13.17' -Registrations $entries -Runner $bad -PackageCache $cache } catch { $red = $_.Exception.Message }
Write-Host ('REMOVAL_RED=' + $red)
$uncoded = @(@{ kind = 'core'; name = 'PythonCore 3.13'; code = ''; install_path = $root })
$noCodes = 'NO-THROW'
try { $null = Invoke-PerplPythonRegistryRemoval -PyDir $fresh -Version '3.13.17' -Registrations $uncoded -Runner $runner -PackageCache $cache } catch { $noCodes = $_.Exception.Message }
Write-Host ('NO_CODES=' + $noCodes)
$global:Calls.Clear()
$empty = Invoke-PerplPythonRegistryRemoval -PyDir $absent -Version '3.13.17' -Registrations @() -Runner $runner -PackageCache $cache
Write-Host ('REMOVAL_EMPTY=' + (@($empty).Count) + '|CALLS=' + (@($global:Calls).Count))
$global:Calls.Clear()
$global:MakeExe = $true
$cleared = Clear-PerplPythonRegistryLeftover -PyDir $fresh -Version '3.13.17' -Registrations $entries -Runner $runner -PackageCache $cache
Write-Host ('CLEAR_RESULT=' + $cleared + '|CALLS=' + (@($global:Calls).Count))
Write-Host ('CLEAR_JOURNAL=' + ($global:Journal -join ' ; '))
"""

    def _run(self):
        import subprocess
        import tempfile

        pwsh = _pwsh()
        if pwsh is None:
            self.skipTest("pwsh недоступен: живая проверка снятия регистрации не идёт")
        tmp = Path(tempfile.mkdtemp(prefix="perpl-python-registry-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(tmp, ignore_errors=True))
        harness = tmp / "registry-removal.ps1"
        harness.write_text(self.HARNESS, encoding="ascii")
        proc = subprocess.run(
            [pwsh, "-NoProfile", "-NonInteractive", "-File", str(harness), "-Module", str(MODULES / "02-python.ps1"), "-Work", str(tmp)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300,
        )
        out = proc.stdout + proc.stderr
        self.assertIn("SEGMENT=OK", out, out)
        return out

    def test_path_boundary_rules(self):
        out = self._run()
        self.assertIn("PATH_INSIDE=True", out, out)
        self.assertIn("PATH_SIBLING=False", out, "каталог python2 принят за наш python: " + out)
        self.assertIn("PATH_QUOTED=True", out, out)
        self.assertIn("PATH_CASE=True", out, out)
        self.assertIn("PATH_OTHER=False", out, out)
        self.assertIn("PATH_SLASH=True", out, out)

    def test_install_arguments_keep_the_registered_keys(self):
        out = self._run()
        self.assertIn('ARGS=/quiet InstallAllUsers=1 TargetDir="', out, out)
        self.assertIn("Include_test=0 Include_launcher=0 PrependPath=0", out, out)

    def test_repair_order_is_core_then_exe(self):
        out = self._run()
        self.assertIn("ORDER={A785CE7C-0000-0000-0000-000000000001},{7E8C62E5-0000-0000-0000-000000000002},{0F113663-0000-0000-0000-000000000007}",
                      out, "порядок ремонта не core, не exe или сбит: " + out)

    def test_plan_prefers_its_own_version_bundle_and_falls_back_to_msiexec(self):
        out = self._run()
        self.assertIn("PLAN_BUNDLE=bundle|python-3.13.17-amd64.exe|", out, "выбран не бандл своей версии: " + out)
        self.assertIn("PLAN_MSI=msiexec|", out, out)

    def test_plan_finds_the_bundle_in_the_profile_cache(self):
        out = self._run()
        self.assertIn("PLAN_PROFILE=bundle|python-3.13.17-amd64.exe", out,
                      "бандл не найден в кэше профиля: " + out)

    def test_files_present_means_plain_uninstall(self):
        out = self._run()
        self.assertIn("PRESENT=1|1|/uninstall /quiet", out, "при живых файлах лишние шаги: " + out)

    def test_files_present_without_bundle_removes_by_product_codes(self):
        out = self._run()
        self.assertIn("PRESENT_NOBUNDLE=3|3|/x {A785CE7C-0000-0000-0000-000000000001} /quiet /norestart", out,
                      "без бандла снятие по кодам не пошло: " + out)

    def test_missing_files_are_repaired_core_then_exe_before_uninstall(self):
        out = self._run()
        self.assertIn("ABSENT_STEPS=4|repair={A785CE7C-0000-0000-0000-000000000001},", out,
                      "ремонт идёт не по кодам продуктов: " + out)
        self.assertIn("ABSENT_CALLS=4|/fa {A785CE7C-0000-0000-0000-000000000001} /qn || /fa {7E8C62E5-0000-0000-0000-000000000002} /qn || /fa {0F113663-0000-0000-0000-000000000007} /qn || /uninstall /quiet",
                      out, "ремонт идёт не в порядке core, exe, остальные или бандл не последний: " + out)

    def test_missing_files_without_a_repaired_python_exe_are_red(self):
        out = self._run()
        self.assertNotIn("NO_EXE=NO-THROW", out, "после ремонта без python.exe снятие прошло молча: " + out)
        self.assertIn("python.exe не появился", out, "нет красного с причиной после ремонта: " + out)

    def test_failed_repair_is_red_and_uncoded_registration_refuses(self):
        out = self._run()
        self.assertIn("REMOVAL_RED=boom from runner", out, "неуспех ремонта проглочен: " + out)
        self.assertNotIn("NO_CODES=NO-THROW", out, "регистрация без кодов продуктов прошла молча: " + out)
        self.assertIn("кодов продуктов", out, out)

    def test_nothing_to_remove_is_not_an_error(self):
        out = self._run()
        self.assertIn("REMOVAL_EMPTY=0|CALLS=0", out, out)

    def test_preinstall_cleanup_logs_the_case(self):
        out = self._run()
        self.assertIn("CLEAR_RESULT=True|CALLS=4", out, "остаток не снят или снят не тем путём: " + out)
        self.assertIn("CLEAR_JOURNAL=info|python.registry-leftover|registration-without-python-exe|bundle", out,
                      "случай остатка не записан отдельной строкой с причиной: " + out)


class TestNgrokRollbackLive(unittest.TestCase):
    """Живой прогон шага 05: тело шага берётся из самого модуля и исполняется.

    Проверяется отказ после Copy-Item (бинарник из архива не совпал с манифестом)
    и отказ загрузки до копирования. Регистрация отката после & $fetch оставляет
    распакованный ngrok.exe на площадке, снятие уборки временных файлов оставляет
    архив и каталог распаковки — оба случая переводят тесты в красный.

    Отклонение окружения: хост не Windows, поэтому в тексте шага разделители
    пути в двух литералах ('ngrok\\ngrok.exe' и 'state\\backup') заменяются на
    прямые перед вызовом. Логика шага не меняется, меняется только запись пути.
    """

    HARNESS = r"""param([string]$Module)
$ErrorActionPreference = 'Stop'

# Stubs only for what the body of step 05 calls.
function Assert-PerplManifestEntry { param($Entry, $Name) }
function Get-PerplFileHash { param($Path) (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash }
function Invoke-PerplDownload { param($Url, $OutFile, $ExpectedSize, $ExpectedSha256)
    if ($script:Download -eq 'fail') { throw 'download failed on the stand' }
    Copy-Item -LiteralPath $script:SourceZip -Destination $OutFile -Force
}
function Invoke-PerplProcess { param($FilePath, $Arguments, $WorkingDirectory, $TimeoutSec)
    return @{ stdout = 'ngrok version 3.39.11' }
}
# Signature of the installed binary is checked by step 05 since the 8r4 review:
# the stand returns a valid ngrok signer by default, and case G asks for a broken
# status on purpose.
function Get-AuthenticodeSignature { param($LiteralPath)
    return @{ Status = $script:SigStatus; SignerCertificate = @{
        Subject = 'CN=ngrok, Inc., O=ngrok, Inc., L=San Francisco, S=California, C=US'
        Thumbprint = 'C1C9BFD40F4A6DBE7CA9023602390685E4CDCE4D' } }
}
function Write-PerplJournal { param($Event, $Step, $Data)
    $script:JournalLines += ,@{ event = $Event; step = $Step; data = $Data }
}
function Get-MpPreference { return @{ ExclusionPath = @($script:Root) } }
function Add-MpPreference { param($ExclusionPath) }

$script:RollbackStack = @()
$script:RollbackErrors = 0
$script:SigStatus = 'Valid'
$script:JournalLines = @()
function Register-PerplRollback { param([scriptblock]$Undo, [object[]]$UndoArgs = @())
    $script:RollbackStack += ,@{ block = $Undo; args = @($UndoArgs) }
}
function Invoke-RollbackAll {
    for ($i = $script:RollbackStack.Count - 1; $i -ge 0; $i--) {
        $entry = $script:RollbackStack[$i]
        $undoArgs = [object[]]$entry.args
        try { & $entry.block @undoArgs } catch { $script:RollbackErrors = $script:RollbackErrors + 1 }
    }
    $script:RollbackStack = @()
}

$text = [IO.File]::ReadAllText($Module)
$anchor = "Invoke-PerplStep -Name 'ngrok' -Body {"
$start = $text.IndexOf($anchor)
if ($start -lt 0) { Write-Host 'BODY=MISSING'; exit 2 }
$open = $start + $anchor.Length - 1
$close = $text.IndexOf("`n}", $open)
if ($close -lt 0) { Write-Host 'BODY=MISSING'; exit 2 }
$body = $text.Substring($open + 1, $close - $open - 1)
$body = $body.Replace("'ngrok\ngrok.exe'", "'ngrok/ngrok.exe'")
$body = $body.Replace("'state\backup'", "'state/backup'")
if ($body.IndexOf('Register-PerplRollback') -lt 0) { Write-Host 'BODY=NO-ROLLBACK'; exit 2 }
$script:step = [scriptblock]::Create($body)
Write-Host 'BODY=OK'

# The step body is executed the way Invoke-PerplStep does it: a failure runs the
# registered rollback and the harness records the message instead of dying.
function Run-Step {
    try { & $script:step } catch {
        $script:StepFailed = $true
        $script:StepMessage = $_.Exception.Message
        Invoke-RollbackAll
    }
}

$goodLen = (Get-Item -LiteralPath $env:PERPL_GOOD_EXE).Length
$goodSha = (Get-FileHash -LiteralPath $env:PERPL_GOOD_EXE -Algorithm SHA256).Hash

function Reset-Run { param($RootName)
    $script:RollbackStack = @()
    $script:RollbackErrors = 0
    $script:StepFailed = $false
    $script:StepMessage = ''
    $script:Download = 'ok'
    $script:SigStatus = 'Valid'
    $script:JournalLines = @()
    $script:SourceZip = $env:PERPL_BAD_ZIP
    $script:Root = Join-Path $env:PERPL_SCRATCH $RootName
    New-Item -ItemType Directory -Path $script:Root -Force | Out-Null
    Get-ChildItem -LiteralPath $env:TEMP -Filter 'perpl-ngrok*' -Force | Remove-Item -Recurse -Force
}

# A: fresh install, the archive unpacks a binary that does not match the manifest.
Reset-Run 'a'
$m = @{ manifest = @{ entries = @{ ngrok = @{
    archive_url = 'https://example.invalid/ngrok.zip'
    size_bytes = $goodLen; sha256 = $goodSha
    archive_size_bytes = 1; archive_sha256 = 'X' } } } }
Run-Step
Write-Host ('A_FAILED=' + $script:StepFailed)
Write-Host ('A_MESSAGE=' + $script:StepMessage)
Write-Host ('A_EXE=' + (Test-Path -LiteralPath (Join-Path $script:Root 'ngrok/ngrok.exe')))
Write-Host ('A_TEMP=' + (@(Get-ChildItem -LiteralPath $env:TEMP -Filter 'perpl-ngrok*' -Force).Count))
Write-Host ('A_RBERR=' + $script:RollbackErrors)

# B: a foreign binary is already in place, the replacement fails after the copy.
Reset-Run 'b'
New-Item -ItemType Directory -Path (Join-Path $script:Root 'ngrok') -Force | Out-Null
Set-Content -LiteralPath (Join-Path $script:Root 'ngrok/ngrok.exe') -Value 'OLD' -NoNewline
$m = @{ manifest = @{ entries = @{ ngrok = @{
    archive_url = 'https://example.invalid/ngrok.zip'
    size_bytes = $goodLen; sha256 = $goodSha
    archive_size_bytes = 1; archive_sha256 = 'X' } } } }
Run-Step
Write-Host ('B_FAILED=' + $script:StepFailed)
Write-Host ('B_MESSAGE=' + $script:StepMessage)
Write-Host ('B_EXE=' + (Test-Path -LiteralPath (Join-Path $script:Root 'ngrok/ngrok.exe')))
Write-Host ('B_CONTENT=' + (Get-Content -LiteralPath (Join-Path $script:Root 'ngrok/ngrok.exe') -Raw))
Write-Host ('B_TEMP=' + (@(Get-ChildItem -LiteralPath $env:TEMP -Filter 'perpl-ngrok*' -Force).Count))
Write-Host ('B_RBERR=' + $script:RollbackErrors)

# C: the download fails before anything is copied.
Reset-Run 'c'
$script:Download = 'fail'
$m = @{ manifest = @{ entries = @{ ngrok = @{
    archive_url = 'https://example.invalid/ngrok.zip'
    size_bytes = $goodLen; sha256 = $goodSha
    archive_size_bytes = 1; archive_sha256 = 'X' } } } }
Run-Step
Write-Host ('C_FAILED=' + $script:StepFailed)
Write-Host ('C_MESSAGE=' + $script:StepMessage)
Write-Host ('C_EXE=' + (Test-Path -LiteralPath (Join-Path $script:Root 'ngrok/ngrok.exe')))
Write-Host ('C_TEMP=' + (@(Get-ChildItem -LiteralPath $env:TEMP -Filter 'perpl-ngrok*' -Force).Count))
Write-Host ('C_RBERR=' + $script:RollbackErrors)

# D: the archive matches the manifest, the step succeeds and leaves no temp files.
Reset-Run 'd'
$script:SourceZip = $env:PERPL_GOOD_ZIP
$m = @{ manifest = @{ entries = @{ ngrok = @{
    archive_url = 'https://example.invalid/ngrok.zip'
    size_bytes = $goodLen; sha256 = $goodSha
    archive_size_bytes = 1; archive_sha256 = 'X' } } } }
Run-Step
Write-Host ('D_FAILED=' + $script:StepFailed)
$installPath = Join-Path $script:Root 'ngrok/ngrok.exe'
Write-Host ('D_EXE=' + (Test-Path -LiteralPath $installPath))
if (Test-Path -LiteralPath $installPath) {
    Write-Host ('D_HASH=' + (Get-FileHash -LiteralPath $installPath -Algorithm SHA256).Hash)
}
Write-Host ('D_TEMP=' + (@(Get-ChildItem -LiteralPath $env:TEMP -Filter 'perpl-ngrok*' -Force).Count))
# G: the installed binary has no valid signature, step 05 fails as a normal red.
Reset-Run 'g'
$script:SigStatus = 'NotSigned'
$script:SourceZip = $env:PERPL_GOOD_ZIP
$m = @{ manifest = @{ entries = @{ ngrok = @{
    archive_url = 'https://example.invalid/ngrok.zip'
    size_bytes = $goodLen; sha256 = $goodSha
    archive_size_bytes = 1; archive_sha256 = 'X' } } } }
Run-Step
Write-Host ('G_FAILED=' + $script:StepFailed)
Write-Host ('G_MESSAGE=' + $script:StepMessage)

# E: the archive has no ngrok.exe inside, the copy fails after the unpack.
Reset-Run 'e'
$script:SourceZip = $env:PERPL_WRONG_ZIP
$m = @{ manifest = @{ entries = @{ ngrok = @{
    archive_url = 'https://example.invalid/ngrok.zip'
    size_bytes = $goodLen; sha256 = $goodSha
    archive_size_bytes = 1; archive_sha256 = 'X' } } } }
Run-Step
Write-Host ('E_FAILED=' + $script:StepFailed)
Write-Host ('E_MESSAGE=' + $script:StepMessage)
Write-Host ('E_EXE=' + (Test-Path -LiteralPath (Join-Path $script:Root 'ngrok/ngrok.exe')))
Write-Host ('E_TEMP=' + (@(Get-ChildItem -LiteralPath $env:TEMP -Filter 'perpl-ngrok*' -Force).Count))
Write-Host ('E_RBERR=' + $script:RollbackErrors)
# F: a foreign binary is in place and the replacement archive has no ngrok.exe.
Reset-Run 'f'
New-Item -ItemType Directory -Path (Join-Path $script:Root 'ngrok') -Force | Out-Null
Set-Content -LiteralPath (Join-Path $script:Root 'ngrok/ngrok.exe') -Value 'OLD' -NoNewline
$script:SourceZip = $env:PERPL_WRONG_ZIP
$m = @{ manifest = @{ entries = @{ ngrok = @{
    archive_url = 'https://example.invalid/ngrok.zip'
    size_bytes = $goodLen; sha256 = $goodSha
    archive_size_bytes = 1; archive_sha256 = 'X' } } } }
Run-Step
Write-Host ('F_FAILED=' + $script:StepFailed)
Write-Host ('F_EXE=' + (Test-Path -LiteralPath (Join-Path $script:Root 'ngrok/ngrok.exe')))
Write-Host ('F_CONTENT=' + (Get-Content -LiteralPath (Join-Path $script:Root 'ngrok/ngrok.exe') -Raw))
Write-Host ('F_TEMP=' + (@(Get-ChildItem -LiteralPath $env:TEMP -Filter 'perpl-ngrok*' -Force).Count))
Write-Host ('F_RBERR=' + $script:RollbackErrors)
Write-Host 'DONE=1'
"""

    GOOD = b"GOOD-NGROK-PAYLOAD\n"
    BAD = b"BAD-NGROK-PAYLOAD\n"

    def _run(self):
        import shutil
        import subprocess
        import tempfile
        import zipfile

        pwsh = _pwsh()
        if pwsh is None:
            self.skipTest("pwsh недоступен: живой прогон отката шага 05 не идёт")
        tmp = Path(tempfile.mkdtemp(prefix="perpl-ngrok-rollback-"))
        self.addCleanup(lambda: shutil.rmtree(tmp, ignore_errors=True))
        good_exe = tmp / "good-ngrok.exe"
        good_exe.write_bytes(self.GOOD)
        for name, payload in (("good.zip", self.GOOD), ("bad.zip", self.BAD)):
            with zipfile.ZipFile(tmp / name, "w") as zf:
                zf.writestr("ngrok.exe", payload)
        with zipfile.ZipFile(tmp / "wrong.zip", "w") as zf:
            zf.writestr("not-ngrok.exe", self.GOOD)
        harness = tmp / "ngrok-rollback.ps1"
        harness.write_text(self.HARNESS, encoding="ascii")
        env = dict(os.environ)
        env["PERPL_SCRATCH"] = str(tmp)
        env["PERPL_GOOD_EXE"] = str(good_exe)
        env["PERPL_GOOD_ZIP"] = str(tmp / "good.zip")
        env["PERPL_BAD_ZIP"] = str(tmp / "bad.zip")
        env["PERPL_WRONG_ZIP"] = str(tmp / "wrong.zip")
        env["TEMP"] = str(tmp / "temp")
        env["TMP"] = str(tmp / "temp")
        (tmp / "temp").mkdir()
        proc = subprocess.run(
            [pwsh, "-NoProfile", "-NonInteractive", "-File", str(harness),
             "-Module", str(MODULES / "05-ngrok.ps1")],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=180, env=env,
        )
        return proc.stdout + proc.stderr

    def test_step_body_is_executed_from_the_module(self):
        out = self._run()
        self.assertIn("BODY=OK", out, "тело шага 05 не найдено в модуле: " + out)
        self.assertIn("DONE=1", out, "стенд не доработал до конца: " + out)

    def test_rollback_removes_the_unpacked_binary_after_a_failed_copy(self):
        out = self._run()
        self.assertIn("A_FAILED=True", out, "отказ после копирования не воспроизведён: " + out)
        self.assertIn("не совпал с манифестом", out,
                      "исключение пришло не от сверки с манифестом: " + out)
        self.assertIn("A_EXE=False", out,
                      "распакованный ngrok.exe остался после отката: " + out)
        self.assertIn("A_RBERR=0", out, "откат прошёл с ошибкой: " + out)

    def test_failed_copy_leaves_no_download_or_unpack_behind(self):
        out = self._run()
        for mark in ("A_TEMP=0", "B_TEMP=0", "C_TEMP=0"):
            self.assertIn(mark, out, "временный архив или каталог распаковки остался: " + out)

    def test_rollback_restores_the_previous_binary_after_a_failed_replacement(self):
        out = self._run()
        self.assertIn("B_FAILED=True", out, "отказ при замене не воспроизведён: " + out)
        self.assertIn("B_EXE=True", out, "прежний бинарник не вернулся на место: " + out)
        self.assertIn("B_CONTENT=OLD", out,
                      "на месте остался несовпавший файл вместо прежнего: " + out)
        self.assertIn("B_RBERR=0", out, "откат прошёл с ошибкой: " + out)

    def test_download_failure_before_the_copy_leaves_nothing_behind(self):
        out = self._run()
        self.assertIn("C_FAILED=True", out, "отказ загрузки не воспроизведён: " + out)
        self.assertIn("C_EXE=False", out, "после отказа загрузки появился бинарник: " + out)
        self.assertIn("C_RBERR=0", out, "откат прошёл с ошибкой: " + out)

    def test_failed_copy_after_unpack_leaves_no_download_or_unpack_behind(self):
        out = self._run()
        self.assertIn("E_FAILED=True", out, "отказ на копировании не воспроизведён: " + out)
        self.assertIn("E_EXE=False", out, "бинарник появился при отказе копирования: " + out)
        self.assertIn("E_TEMP=0", out,
                      "после отказа на копировании остались архив или каталог распаковки: " + out)
        self.assertIn("E_RBERR=0", out, "откат прошёл с ошибкой: " + out)

    def test_failed_replacement_after_unpack_restores_and_cleans_up(self):
        out = self._run()
        self.assertIn("F_FAILED=True", out, "отказ при замене не воспроизведён: " + out)
        self.assertIn("F_CONTENT=OLD", out, "прежний бинарник не вернулся после отказа: " + out)
        self.assertIn("F_TEMP=0", out,
                      "после отказа замены остались архив или каталог распаковки: " + out)
        self.assertIn("F_RBERR=0", out, "откат прошёл с ошибкой: " + out)

    def test_invalid_signature_fails_the_step_as_a_normal_red(self):
        out = self._run()
        self.assertIn("G_FAILED=True", out, "невалидная подпись не дала штатный красный: " + out)
        self.assertIn("подпись ngrok.exe не подтверждена", out,
                      "отказ пришёл не от проверки подписи: " + out)

    def test_matching_archive_installs_and_cleans_temp_files(self):
        import hashlib

        out = self._run()
        self.assertIn("D_FAILED=False", out, "исправный путь шага завершился отказом: " + out)
        self.assertIn("D_EXE=True", out, "бинарник не установлен: " + out)
        self.assertIn("D_HASH=" + hashlib.sha256(self.GOOD).hexdigest().upper(), out,
                      "установленный бинарник не совпал с архивом: " + out)
        self.assertIn("D_TEMP=0", out, "после успеха остались временные файлы: " + out)


class TestNodeRollbackLive(unittest.TestCase):
    """Живой прогон откатной части модуля 03: текст берётся из самого модуля.

    Проверяются оба места, которые правились под пустой каталог releases\\node:
    вычисление $madeBase и тело отката. Исполняется живой текст модуля, поэтому
    отключение уборки, подмена $madeBase на $false и снятие проверки на пустоту
    переводят тесты в красный.
    """

    HARNESS = """param([string]$Module)
$text = [IO.File]::ReadAllText($Module)
$m = [regex]::Match($text, '(?s)Register-PerplRollback -Undo \\{\\r?\\n(.*?)\\r?\\n    \\} -UndoArgs')
if (-not $m.Success) { Write-Host 'SEGMENT=MISSING'; exit 2 }
$undo = [scriptblock]::Create($m.Groups[1].Value)
$c = [regex]::Match($text, '(?m)^    \\$madeBase = (.+)$')
if (-not $c.Success) { Write-Host 'MADEBASE=MISSING'; exit 2 }
$madeExpr = $c.Groups[1].Value
Write-Host 'SEGMENT=OK'
$dist = 'node-v22.24.0-win-x64'

# A: releases\\node was created by this run, there is no previous version.
$rootA = Join-Path $env:PERPL_SCRATCH 'a'
New-Item -ItemType Directory -Path $rootA -Force | Out-Null
$nodeBase = Join-Path $rootA 'releases\\node'
$made = Invoke-Expression $madeExpr
$nd = Join-Path $nodeBase $dist
New-Item -ItemType Directory -Path $nd -Force | Out-Null
Set-Content -LiteralPath (Join-Path $nd 'node.exe') -Value 'NEW' -NoNewline
& $undo $nd $nodeBase $made $null $dist
Write-Host ('A_MADE=' + $made)
Write-Host ('A_ND=' + (Test-Path -LiteralPath $nd))
Write-Host ('A_BASE=' + (Test-Path -LiteralPath $nodeBase))

# B: releases\\node existed before the install and holds a foreign file, no previous version.
$rootB = Join-Path $env:PERPL_SCRATCH 'b'
$nodeBase = Join-Path $rootB 'releases\\node'
New-Item -ItemType Directory -Path $nodeBase -Force | Out-Null
Set-Content -LiteralPath (Join-Path $nodeBase 'keep.txt') -Value 'KEEP' -NoNewline
$made = Invoke-Expression $madeExpr
$nd = Join-Path $nodeBase $dist
New-Item -ItemType Directory -Path $nd -Force | Out-Null
Set-Content -LiteralPath (Join-Path $nd 'node.exe') -Value 'NEW' -NoNewline
& $undo $nd $nodeBase $made $null $dist
Write-Host ('B_MADE=' + $made)
Write-Host ('B_ND=' + (Test-Path -LiteralPath $nd))
Write-Host ('B_BASE=' + (Test-Path -LiteralPath $nodeBase))
Write-Host ('B_KEEP=' + (Get-Content -LiteralPath (Join-Path $nodeBase 'keep.txt') -Raw))

# C: the previous version went to the backup and comes back on undo.
$rootC = Join-Path $env:PERPL_SCRATCH 'c'
$nodeBase = Join-Path $rootC 'releases\\node'
New-Item -ItemType Directory -Path $nodeBase -Force | Out-Null
$made = Invoke-Expression $madeExpr
$bkp = Join-Path $rootC 'state\\backup\\node-20270101T000000'
$oldDir = Join-Path $bkp $dist
New-Item -ItemType Directory -Path $oldDir -Force | Out-Null
Set-Content -LiteralPath (Join-Path $oldDir 'node.exe') -Value 'OLD' -NoNewline
$nd = Join-Path $nodeBase $dist
New-Item -ItemType Directory -Path $nd -Force | Out-Null
Set-Content -LiteralPath (Join-Path $nd 'node.exe') -Value 'NEW' -NoNewline
& $undo $nd $nodeBase $made $bkp $dist
Write-Host ('C_MADE=' + $made)
Write-Host ('C_BASE=' + (Test-Path -LiteralPath $nodeBase))
Write-Host ('C_NODE=' + (Get-Content -LiteralPath (Join-Path $nd 'node.exe') -Raw))

# D: the base was created by the install but already holds a foreign version: keep it.
$rootD = Join-Path $env:PERPL_SCRATCH 'd'
New-Item -ItemType Directory -Path $rootD -Force | Out-Null
$nodeBase = Join-Path $rootD 'releases\\node'
$made = Invoke-Expression $madeExpr
$nd = Join-Path $nodeBase $dist
New-Item -ItemType Directory -Path $nd -Force | Out-Null
Set-Content -LiteralPath (Join-Path $nd 'node.exe') -Value 'NEW' -NoNewline
$other = Join-Path $nodeBase 'node-v20.0.0-win-x64'
New-Item -ItemType Directory -Path $other -Force | Out-Null
Set-Content -LiteralPath (Join-Path $other 'node.exe') -Value 'OTHER' -NoNewline
& $undo $nd $nodeBase $made $null $dist
Write-Host ('D_MADE=' + $made)
Write-Host ('D_ND=' + (Test-Path -LiteralPath $nd))
Write-Host ('D_BASE=' + (Test-Path -LiteralPath $nodeBase))
Write-Host ('D_OTHER=' + (Get-Content -LiteralPath (Join-Path $other 'node.exe') -Raw))

# E: releases\\node existed before the install and was empty: undo must keep it.
$rootE = Join-Path $env:PERPL_SCRATCH 'e'
$nodeBase = Join-Path $rootE 'releases\\node'
New-Item -ItemType Directory -Path $nodeBase -Force | Out-Null
$made = Invoke-Expression $madeExpr
$nd = Join-Path $nodeBase $dist
New-Item -ItemType Directory -Path $nd -Force | Out-Null
Set-Content -LiteralPath (Join-Path $nd 'node.exe') -Value 'NEW' -NoNewline
& $undo $nd $nodeBase $made $null $dist
Write-Host ('E_MADE=' + $made)
Write-Host ('E_ND=' + (Test-Path -LiteralPath $nd))
Write-Host ('E_BASE=' + (Test-Path -LiteralPath $nodeBase))
Write-Host ('E_EMPTY=' + (@(Get-ChildItem -LiteralPath $nodeBase -Force).Count -eq 0))
Write-Host ('ERRORS=' + $Error.Count)
"""

    def _run(self):
        import subprocess
        import tempfile

        pwsh = _pwsh()
        if pwsh is None:
            self.skipTest("pwsh недоступен: живой прогон отката модуля 03 не идёт")
        tmp = Path(tempfile.mkdtemp(prefix="perpl-node-rollback-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(tmp, ignore_errors=True))
        harness = tmp / "node-rollback.ps1"
        harness.write_text(self.HARNESS, encoding="ascii")
        env = dict(__import__("os").environ)
        env["PERPL_SCRATCH"] = str(tmp)
        proc = subprocess.run(
            [pwsh, "-NoProfile", "-NonInteractive", "-File", str(harness),
             "-Module", str(MODULES / "03-node.ps1")],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=180, env=env,
        )
        return proc.stdout + proc.stderr

    def test_rollback_removes_the_base_created_by_the_install(self):
        out = self._run()
        self.assertIn("SEGMENT=OK", out, "откат в модуле 03 не найден: " + out)
        self.assertIn("A_MADE=True", out, "каталог до установки считался существующим: " + out)
        self.assertIn("A_ND=False", out, "новая версия осталась после отката: " + out)
        self.assertIn("A_BASE=False", out,
                      "пустой releases\\node остался после отката: " + out)

    def test_rollback_keeps_the_base_that_existed_before_the_install(self):
        out = self._run()
        self.assertIn("B_MADE=False", out, "существовавший каталог считался созданным: " + out)
        self.assertIn("B_ND=False", out, "новая версия осталась после отката: " + out)
        self.assertIn("B_BASE=True", out,
                      "откат убрал releases\\node, которого установка не создавала: " + out)
        self.assertIn("B_KEEP=KEEP", out, "откат тронул чужой файл в каталоге: " + out)

    def test_rollback_brings_the_previous_version_back(self):
        out = self._run()
        self.assertIn("C_MADE=False", out, "существовавший каталог считался созданным: " + out)
        self.assertIn("C_BASE=True", out, "откат убрал существовавший releases\\node: " + out)
        self.assertIn("C_NODE=OLD", out,
                      "прежняя версия не вернулась на прежнее место: " + out)

    def test_rollback_runs_without_errors(self):
        out = self._run()
        self.assertIn("ERRORS=0", out,
                      "откат оставил ошибки в потоке: " + out)

    def test_rollback_keeps_the_base_that_was_empty_before_the_install(self):
        out = self._run()
        self.assertIn("E_MADE=False", out, "существовавший каталог считался созданным: " + out)
        self.assertIn("E_ND=False", out, "новая версия осталась после отката: " + out)
        self.assertIn("E_BASE=True", out,
                      "откат убрал пустой releases\\node, который был до установки: " + out)

    def test_rollback_keeps_the_base_that_is_not_empty(self):
        out = self._run()
        self.assertIn("D_MADE=True", out, "каталог до установки считался существующим: " + out)
        self.assertIn("D_ND=False", out, "новая версия осталась после отката: " + out)
        self.assertIn("D_BASE=True", out,
                      "откат убрал каталог, в котором осталась чужая версия: " + out)
        self.assertIn("D_OTHER=OTHER", out, "откат тронул чужую версию в каталоге: " + out)


class TestPostgresRuntimePreconditionLive(unittest.TestCase):
    """pg_ctl падал кодом 0xC0000135 без причины: на FOK нет среды Visual C++ x64.

    Окно FOK, 01.01.2027: шаг agentsecrets краснел на pg_ctl.exe из архива
    PostgreSQL 17.2 с кодом 0xC0000135 (STATUS_DLL_NOT_FOUND). Проверка должна
    называть причину и путь решения, а не отдавать голый код возврата. Функции
    берутся из модуля как есть; подменяется только вызов процесса, чтобы
    проверить второй рубеж — отказ загрузчика при наличной среде.
    """

    HARNESS = """param([string]$Module, [string]$Root)
$ErrorActionPreference = 'Stop'
function Invoke-PerplStep { param($Name, $Body) }
. $Module
$pgBin = Join-Path $Root 'bin'
$sysroot = Join-Path $Root 'sysroot'
$null = New-Item -ItemType Directory -Path $pgBin -Force
$null = New-Item -ItemType Directory -Path (Join-Path $sysroot 'System32') -Force
$env:SystemRoot = $sysroot
function Probe([string]$label, [scriptblock]$body) {
    try { $null = & $body; Write-Host ($label + '=OK') }
    catch { Write-Host ($label + '=FAIL|' + $_.Exception.Message) }
}
Probe 'NONE' { Assert-PerplPostgresRuntime -PgBin $pgBin }
$null = New-Item -ItemType File -Path (Join-Path $sysroot 'System32/vcruntime140.dll') -Force
$null = New-Item -ItemType File -Path (Join-Path $sysroot 'System32/msvcp140.dll') -Force
Probe 'SYSTEM' { Assert-PerplPostgresRuntime -PgBin $pgBin }
Remove-Item -LiteralPath (Join-Path $sysroot 'System32/vcruntime140.dll') -Force
Remove-Item -LiteralPath (Join-Path $sysroot 'System32/msvcp140.dll') -Force
$null = New-Item -ItemType File -Path (Join-Path $pgBin 'vcruntime140.dll') -Force
$null = New-Item -ItemType File -Path (Join-Path $pgBin 'msvcp140.dll') -Force
Probe 'LOCAL' { Assert-PerplPostgresRuntime -PgBin $pgBin }
Remove-Item -LiteralPath (Join-Path $pgBin 'msvcp140.dll') -Force
Probe 'PARTIAL' { Assert-PerplPostgresRuntime -PgBin $pgBin }
$null = New-Item -ItemType File -Path (Join-Path $pgBin 'msvcp140.dll') -Force
function Invoke-PerplProcess { param($FilePath, $Arguments, $WorkingDirectory, $TimeoutSec)
    return @{ exit = 0; stdout = "pg_ctl (PostgreSQL) 17.2`n"; stderr = '' } }
try { $v = Get-PerplPostgresVersion -PgCtl (Join-Path $pgBin 'pg_ctl.exe') -PgBin $pgBin
    Write-Host ('VERSION=OK|' + $v) }
catch { Write-Host ('VERSION=FAIL|' + $_.Exception.Message) }
function Invoke-PerplProcess { param($FilePath, $Arguments, $WorkingDirectory, $TimeoutSec)
    throw ($FilePath + ' returned -1073741515, expected 0. stderr: . stdout: ') }
Probe 'LOADER' { Get-PerplPostgresVersion -PgCtl (Join-Path $pgBin 'pg_ctl.exe') -PgBin $pgBin }
Remove-Item -LiteralPath (Join-Path $pgBin 'vcruntime140.dll') -Force
Remove-Item -LiteralPath (Join-Path $pgBin 'msvcp140.dll') -Force
Probe 'CALLSITE' { Get-PerplPostgresVersion -PgCtl (Join-Path $pgBin 'pg_ctl.exe') -PgBin $pgBin }
"""

    def _run(self) -> str:
        import subprocess
        import shutil
        import tempfile

        pwsh = _pwsh()
        if pwsh is None:
            self.skipTest("pwsh недоступен: живая проверка предусловия среды не идёт")
        tmp = Path(tempfile.mkdtemp(prefix="perpl-pg-runtime-"))
        self.addCleanup(lambda: shutil.rmtree(tmp, ignore_errors=True))
        harness = tmp / "pg-runtime.ps1"
        harness.write_text(self.HARNESS, encoding="utf-8")
        root = tmp / "work"
        root.mkdir()
        proc = subprocess.run(
            [pwsh, "-NoProfile", "-NonInteractive", "-File", str(harness),
             "-Module", str(MODULES / "06-agentsecrets.ps1"), "-Root", str(root)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180,
        )
        return proc.stdout + proc.stderr

    def test_missing_runtime_is_a_named_cause_with_the_way_out(self):
        out = self._run()
        self.assertIn("NONE=FAIL|", out, "отсутствие среды не краснит шаг: " + out)
        cause = [line for line in out.splitlines() if line.startswith("NONE=FAIL|")][0]
        self.assertIn("Visual C++ x64 runtime is missing: vcruntime140.dll, msvcp140.dll", cause,
                      "причина не называет недостающие библиотеки: " + cause)
        self.assertIn("0xC0000135 (STATUS_DLL_NOT_FOUND)", cause,
                      "причина не называет код отказа pg_ctl: " + cause)
        self.assertIn("vc_redist.x64.exe", cause, "причина не называет путь решения: " + cause)
        self.assertIn("then rerun module 06-agentsecrets", cause,
                      "причина не говорит, что делать после правки: " + cause)
        self.assertIn("bin", cause, "причина не называет каталог бинарника: " + cause)
        self.assertIn("System32", cause, "причина не называет системный каталог: " + cause)

    def test_runtime_is_looked_for_both_next_to_the_binary_and_in_the_system(self):
        out = self._run()
        self.assertIn("SYSTEM=OK", out, "среда в System32 не зачтена: " + out)
        self.assertIn("LOCAL=OK", out, "среда рядом с бинарником не зачтена: " + out)

    def test_only_the_missing_library_is_named(self):
        out = self._run()
        self.assertIn("PARTIAL=FAIL|", out, "нехватка одной библиотеки не краснит шаг: " + out)
        cause = [line for line in out.splitlines() if line.startswith("PARTIAL=FAIL|")][0]
        self.assertIn("msvcp140.dll not found", cause, "недостающая библиотека не названа: " + cause)
        self.assertNotIn("vcruntime140.dll not found", cause,
                         "в причину попала библиотека, которая на месте: " + cause)

    def test_vendor_call_passes_the_live_version_through(self):
        out = self._run()
        self.assertIn("VERSION=OK|pg_ctl (PostgreSQL) 17.2", out,
                      "живой ответ pg_ctl не дошёл до шага: " + out)

    def test_the_version_call_itself_runs_the_precondition(self):
        out = self._run()
        self.assertIn("CALLSITE=FAIL|", out,
                      "вызов версии не проверяет среду: шаг дошёл до бинарника без среды: " + out)
        cause = [line for line in out.splitlines() if line.startswith("CALLSITE=FAIL|")][0]
        self.assertIn("Visual C++ x64 runtime is missing: vcruntime140.dll, msvcp140.dll", cause,
                      "вызов версии не назвал причину: " + cause)
        self.assertNotIn("Original failure", cause,
                         "дошло до вызова процесса, хотя среды нет: " + cause)

    def test_loader_refusal_with_the_runtime_present_names_the_runtime(self):
        out = self._run()
        self.assertIn("LOADER=FAIL|", out, "отказ загрузчика 0xC0000135 не переведён в причину: " + out)
        cause = [line for line in out.splitlines() if line.startswith("LOADER=FAIL|")][0]
        self.assertIn("0xC0000135 (STATUS_DLL_NOT_FOUND)", cause, "код отказа не назван: " + cause)
        self.assertIn("incomplete", cause, "причина не говорит о неполной среде: " + cause)
        self.assertIn("as a whole instead of copying single DLLs", cause,
                      "причина не говорит ставить пакет целиком: " + cause)
        self.assertIn("Original failure", cause, "исходный отказ не сохранён в причине: " + cause)
        self.assertIn("-1073741515", cause, "в причине нет исходного кода возврата: " + cause)


class TestAntivirusRemovalDuringHashLive(unittest.TestCase):
    """Класс отказа «файл исчез или заблокирован антивирусом» (живой случай на FOK).

    Defender снял %TEMP%\\perpl-ngrok.zip.part во время Get-FileHash, и установщик
    показал вторичный красный «Не удается найти свойство "Hash"» на common.psm1:214
    вместо причины. Проверяется новое поведение: исчезнувший файл до вычисления
    хэша и после него даёт первичный красный с причиной и путём, а не падение по
    свойству.
    """

    HARNESS = """$ErrorActionPreference = 'Stop'
Import-Module '__COMMON__' -Force
$gone = Join-Path ([System.IO.Path]::GetTempPath()) ('perpl-av-' + [guid]::NewGuid().ToString('N') + '.bin')
Set-Content -Path $gone -Value 'probe' -NoNewline
Remove-Item $gone -Force
try { $null = Get-PerplFileHash -Path $gone } catch { Write-Host ('CASE1=' + $_.Exception.Message + '|PATH=' + $gone) }
$gone2 = Join-Path ([System.IO.Path]::GetTempPath()) ('perpl-av-' + [guid]::NewGuid().ToString('N') + '.bin')
Set-Content -Path $gone2 -Value 'probe' -NoNewline
Remove-Item $gone2 -Force
$mod = Get-Module | Where-Object { $_.Path -eq '__COMMON__' } | Select-Object -First 1
try { & $mod { param($p) Assert-PerplFileReadable -Path $p -Stage 'после вычисления хэша' } $gone2 } catch { Write-Host ('CASE2=' + $_.Exception.Message + '|PATH=' + $gone2) }
$ok = Join-Path ([System.IO.Path]::GetTempPath()) ('perpl-av-' + [guid]::NewGuid().ToString('N') + '.bin')
Set-Content -Path $ok -Value 'probe' -NoNewline
Write-Host ('CASE3=' + (Get-PerplFileHash -Path $ok))
Remove-Item $ok -Force
"""

    def run_ps(self) -> str:
        """Крутит живой сценарий на настоящем common.psm1, возвращает stdout."""
        import subprocess
        import tempfile

        pwsh = _pwsh()
        if pwsh is None:
            self.skipTest("pwsh недоступен: живой класс отказа антивируса не проверяется")
        script = self.HARNESS.replace("__COMMON__", str(COMMON).replace("'", "''"))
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
        if proc.returncode != 0:
            self.fail(f"pwsh вернул {proc.returncode}: {proc.stderr.strip()[:500]}")
        return proc.stdout

    def test_missing_file_gives_primary_red_with_reason_and_path(self):
        out = self.run_ps()
        for case in ("CASE1=", "CASE2="):
            lines = [line for line in out.splitlines() if line.startswith(case)]
            self.assertEqual(len(lines), 1, f"{case} не снят: {out}")
            value, path = lines[0][len(case):].split("|PATH=")
            self.assertIn("файл исчез или заблокирован антивирусом", value,
                          f"{case} без причины отказа: {value}")
            self.assertIn(path, value, f"{case} без пути файла: {value}")
            self.assertNotIn("Hash", value, f"{case} падает по свойству вместо причины: {value}")
        hashes = [line[len("CASE3="):] for line in out.splitlines() if line.startswith("CASE3=")]
        self.assertEqual(len(hashes), 1, f"живой хэш существующего файла не снят: {out}")
        self.assertRegex(hashes[0], r"^[0-9A-Fa-f]{64}$", f"хэш существующего файла испорчен: {hashes[0]}")

    def test_checks_stand_before_and_after_the_hash_call(self):
        t = COMMON.read_text(encoding="utf-8-sig")
        dl = t[t.index("function Invoke-PerplDownload"):]
        self.assertIn("Assert-PerplFileReadable -Path $tmp -Stage 'после скачивания'", dl,
                      "после скачивания нет проверки файла")
        self.assertLess(dl.index("после скачивания"), dl.index("$actualSize = (Get-Item $tmp).Length"),
                        "размер читается раньше проверки файла")
        self.assertIn("Assert-PerplFileReadable -Path $tmp -Stage 'перед сверкой sha256'", dl,
                      "перед сверкой sha256 нет проверки файла")
        self.assertLess(dl.index("перед сверкой sha256"), dl.index("Get-PerplFileHash -Path $tmp"),
                        "хэш считается раньше проверки файла")
        h = t[t.index("function Get-PerplFileHash"):t.index("function Invoke-PerplDownload")]
        self.assertIn("Get-FileHash -Path $Path -Algorithm $Algorithm -ErrorAction Stop", h,
                      "ошибка Get-FileHash не перехватывается")
        self.assertLess(h.index("перед вычислением хэша"), h.index("Get-FileHash"),
                        "проверка не стоит перед вычислением хэша")
        self.assertIn("Assert-PerplFileReadable -Path $Path -Stage 'после вычисления хэша, хэш не получен'", h,
                      "пустой хэш не проверяется на исчезнувший файл")
        self.assertIn("Assert-PerplFileReadable -Path $Path -Stage 'после вычисления хэша'\n    return $h.Hash", h,
                      "после вычисления хэша нет проверки файла перед возвратом")


class TestNssmGetSingleRead(unittest.TestCase):
    """Одно чтение nssm get на весь установщик (красный 8r5 на 06-agentsecrets).

    nssm отвечает в UTF-16LE. Чтения были размазаны по коду с разной стойкостью к нулям:
    -ne и -contains нули в строке не замечают (живая проверка на laptop_2, PS 5.1),
    -notmatch замечает — поэтому часть сверок проходила случайно, а read-back ObjectName
    8r5 упал на строке с нулевыми байтами.
    """

    def reader_block(self) -> str:
        t = COMMON.read_text(encoding="utf-8-sig")
        self.assertIn("function Get-PerplNssmValue {", t, "нет единой функции чтения nssm get")
        return t.split("function Get-PerplNssmValue {", 1)[1].split("\nfunction ", 1)[0]

    def test_reader_switches_console_to_unicode_and_returns_the_old_one(self):
        block = self.reader_block()
        self.assertIn("$oldEnc = [Console]::OutputEncoding", block, "старая кодировка не сохраняется")
        self.assertIn("[Console]::OutputEncoding = [Text.Encoding]::Unicode", block,
                      "чтение идёт без Unicode-кодировки консоли: строка придёт с нулями")
        self.assertIn("[Console]::OutputEncoding = $oldEnc", block, "старая кодировка не возвращается")
        self.assertLess(block.index("$oldEnc = [Console]::OutputEncoding"),
                        block.index("[Text.Encoding]::Unicode"), "кодировка меняется до сохранения старой")
        self.assertIn("} finally {", block, "кодировка не возвращается в finally")
        self.assertLess(block.index("[Text.Encoding]::Unicode"), block.index("} finally {"),
                        "смена кодировки вне блока finally")
        self.assertLess(block.index("} finally {"), block.index("[Console]::OutputEncoding = $oldEnc"),
                        "старая кодировка возвращается не в finally")

    def test_reader_checks_the_tool_exit_code_after_restoring(self):
        block = self.reader_block()
        self.assertIn("if ($LASTEXITCODE -ne 0) { throw", block,
                      "код возврата nssm не проверяется: пустой ответ неотличим от отказа")
        self.assertIn("nssm get $Parameter", block)
        self.assertLess(block.index("} finally {"), block.index("$LASTEXITCODE"),
                        "код возврата проверяется внутри finally, а не после возврата кодировки")

    def test_no_raw_nssm_get_reads_remain(self):
        for path in (COMMON, MODULES / "08-prefect.ps1", MODULES / "09-limit.ps1"):
            text = path.read_text(encoding="utf-8-sig")
            for m in re.finditer(r"\(& \$[A-Za-z]+ get ", text):
                head = text[:m.start()]
                enclosing = head[head.rindex("function "):].split("{", 1)[0].strip()
                self.assertIn(enclosing, ("function Get-PerplNssmValue", "function Set-PerplNssmEnvironment"),
                              "сырое чтение nssm get вне единой функции в " + path.name + ": " + enclosing)

    def test_modules_read_through_the_single_function(self):
        self.assertIn("Get-PerplNssmValue -NssmPath $NssmPath -ServiceName $ServiceName -Parameter 'AppParameters'",
                      module_text("08-prefect.ps1"), "08-prefect читает nssm get в обход единой функции")
        self.assertIn("Get-PerplNssmValue -NssmPath $nssm -ServiceName $name -Parameter 'AppStdout'",
                      module_text("09-limit.ps1"), "09-limit читает nssm get в обход единой функции")

    def test_comparisons_do_not_strip_around_the_read_value(self):
        for path in (COMMON, MODULES / "08-prefect.ps1", MODULES / "09-limit.ps1"):
            text = path.read_text(encoding="utf-8-sig")
            self.assertNotIn(".Trim() -ne", text,
                             "сверка со снятием пробелов вокруг строки nssm: " + path.name)


class TestNssmGetEncodingLive(unittest.TestCase):
    """Живой прогон единого чтения nssm get на подставном nssm.

    Подставной nssm пишет ровно те байты, что настоящий: UTF-16LE. Чтение без Unicode
    кодировки консоли даёт строку с нулевыми байтами — тогда NULS=True и тест краснеет;
    это и есть ловля мутации «чтение без Unicode». Настоящий nssm.exe не запускается.
    """

    def _run(self, value: str, code: int = 0) -> str:
        import subprocess
        import tempfile

        pwsh = _pwsh()
        if pwsh is None:
            self.skipTest("pwsh недоступен: живое чтение nssm не проверяется")
        if os.name != "posix":
            self.skipTest("подставной nssm — скрипт python: живая проверка только на posix")
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            stub = tmp / "nssm"
            stub.write_text(
                "#!/usr/bin/env python3\n"
                "import os, sys\n"
                "sys.stdout.buffer.write(os.environ.get('NSSM_STUB_VALUE', '').encode('utf-16-le'))\n"
                "sys.stdout.buffer.flush()\n"
                "sys.exit(int(os.environ.get('NSSM_STUB_CODE', '0')))\n",
                encoding="utf-8",
            )
            stub.chmod(0o755)
            body = (
                "$before = [Console]::OutputEncoding.WebName\n"
                f"$nssm = '{stub}'\n"
                "try {\n"
                "  $v = Get-PerplNssmValue -NssmPath $nssm -ServiceName perpl-svc -Parameter ObjectName\n"
                "  Write-Output ('NULS=' + [bool]($v.Contains([char]0)))\n"
                "  Write-Output ('VALUE=' + $v)\n"
                "} catch { Write-Output ('THROW=' + $_.Exception.Message) }\n"
                "Write-Output ('RESTORED=' + ([Console]::OutputEncoding.WebName -eq $before))\n"
            )
            script = tmp / "read.ps1"
            script.write_text(
                "$ErrorActionPreference = 'Stop'\n" + f"Import-Module '{COMMON}' -Force\n" + body,
                encoding="utf-8",
            )
            env = dict(os.environ)
            env["NSSM_STUB_VALUE"] = value
            env["NSSM_STUB_CODE"] = str(code)
            proc = subprocess.run(
                [pwsh, "-NoProfile", "-File", str(script)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
                check=False,
                env=env,
            )
        return proc.stdout + proc.stderr

    def test_value_comes_clean_without_nul_bytes(self):
        out = self._run(".\\pplx_svc\r\n")
        self.assertIn("NULS=False", out, "строка после чтения содержит нулевые байты: " + out)
        self.assertIn("VALUE=.\\pplx_svc", out, out)
        self.assertIn("RESTORED=True", out, "кодировка консоли не вернулась после чтения: " + out)

    def test_tool_failure_is_not_read_as_an_empty_value(self):
        out = self._run("", code=3)
        self.assertIn("THROW=", out, "отказ nssm принят за пустое значение: " + out)
        self.assertIn("вернул 3", out, out)
        self.assertIn("RESTORED=True", out, "кодировка консоли не вернулась после отказа: " + out)


class TestServiceLogonRightBySid(unittest.TestCase):
    """Право «Вход в качестве службы» выдаём сами (живой след 8r5).

    Право выдаёт nssm при set ObjectName, installer его не выдавал, откат и снятие его
    не снимали: после отката в политике остался SID удалённой pplx_svc (…-1040 в
    SeServiceLogonRight, 3994/69E81D48 против базовой 3904/4295B95A, отличие единственное).
    """

    def right_block(self) -> str:
        t = COMMON.read_text(encoding="utf-8-sig")
        self.assertIn("function Set-PerplServiceLogonRight {", t,
                      "нет выдачи права SeServiceLogonRight в common.psm1")
        return t.split("function Set-PerplServiceLogonRight {", 1)[1].split("\nfunction ", 1)[0]

    def cycle_block(self) -> str:
        # Цикл правки политики один на пакет: свойства цикла проверяются в общем
        # помощнике, а выдача права службы держит только своё имя права и ответ.
        t = COMMON.read_text(encoding="utf-8-sig")
        self.assertIn("function Invoke-PerplUserRightPolicy {", t,
                      "нет общего цикла правки политики в common.psm1")
        return t.split("function Invoke-PerplUserRightPolicy {", 1)[1].split("\nfunction ", 1)[0]

    def test_the_right_is_se_service_logon_right(self):
        block = self.right_block()
        self.assertIn("return Invoke-PerplUserRightPolicy -Right 'SeServiceLogonRight' -Sid $Sid -Mode $Mode", block,
                      "право службы не зовёт общий цикл со своим именем права")
        cycle = self.cycle_block()
        self.assertIn("[Parameter(Mandatory=$true)][string]$Right", cycle,
                      "общий цикл не принимает имя права: право службы не выдать")
        self.assertIn("$newLine = $Right + ' = '", cycle,
                      "строка права пишется не тем именем, что передали")

    def test_helper_is_exported(self):
        t = COMMON.read_text(encoding="utf-8-sig")
        self.assertIn("Set-PerplServiceLogonRight", t.split("Export-ModuleMember -Function")[1],
                      "помощник права не экспортирован: снятию установки он недоступен")

    def test_rollback_registers_only_for_the_new_right(self):
        block = self.cycle_block()
        line = ("if ($Mode -eq 'add') { Register-PerplRollback -Undo { param($r, $s) $null = "
                "Invoke-PerplUserRightPolicy -Right $r -Sid $s -Mode remove } -UndoArgs @($Right, $Sid) }")
        self.assertIn(line, block, "откат не снимает выданное право")
        self.assertLess(block.index("already-present"), block.index(line),
                        "откат регистрируется до проверки «право уже стояло»: чужое право унесёт откат")
        self.assertLess(block.index(line), block.index("не выдано: контрольная выгрузка его не содержит"),
                        "откат регистрируется после контрольной выгрузки: выданное право переживёт падение")

    def test_existing_right_is_left_alone(self):
        block = self.cycle_block()
        self.assertIn("if ($Mode -eq 'add' -and $present) { return @{ result = 'already-present'; entries = $entries.Count } }",
                      block, "стоявшее право не отличается от выданного нами")

    def test_entry_matching_is_by_sid_not_text(self):
        block = self.cycle_block()
        self.assertIn("(ConvertTo-PerplRightSid -Entry $_) -eq $Sid", block,
                      "запись права сверяется строкой: secedit пишет локальную учётку именем")
        self.assertNotIn("$entries -contains", block)

    def test_who_grants_the_right_is_documented(self):
        block = self.right_block()
        self.assertIn("nssm", block, "в комментарии нет факта, кто выдаёт право")
        self.assertIn("LsaAddAccountRights", block, "факт выдачи права nssm не подкреплён разбором исходников")

    def test_service_creation_grants_the_right_before_nssm_sets_the_account(self):
        t = COMMON.read_text(encoding="utf-8-sig")
        self.assertIn("$svcSid = Get-PerplAccountSid -Account $ObjectName", t)
        self.assertLess(t.index("$svcSid = Get-PerplAccountSid -Account $ObjectName"),
                        t.index("& $NssmPath set $ServiceName ObjectName $ObjectName $ObjectPassword"),
                        "право выдаётся после того, как nssm поставил учётку: владельца у права нет")
        self.assertLess(t.index("$svcSid = Get-PerplAccountSid -Account $ObjectName"),
                        t.index("& $NssmPath install $ServiceName $Program $Arguments"),
                        "право выдаётся после создания службы")

    def test_uninstall_removes_the_right_by_sid_before_deleting_the_account(self):
        t = UNINSTALL.read_text(encoding="utf-8-sig")
        call = "$null = Set-PerplServiceLogonRight -Sid $svcSid -Mode remove"
        self.assertIn(call, t, "снятие установки не снимает право: висячий SID остаётся в политике")
        self.assertLess(t.index(call), t.index("Remove-LocalUser -Name $n"),
                        "право снимается после удаления учётки: SID уже не разрешается")


class TestServiceLogonRightLive(unittest.TestCase):
    """Живой прогон выдачи и снятия права на подменённом secedit.

    secedit подменяется: выгрузка отдаёт INF-текст политики, configure применяет
    правку, локальная SAM и регистрация отката тоже подменены. Проверяется сама
    логика: выдача только при отсутствии, откат снимает выданное, стоявшее право
    не трогается, запись узнаётся по SID, а не по строке.
    """

    SID = "S-1-5-21-7777777777-8888888888-9999999999-1040"
    NAME = "pplx_svc"
    SPEC = (COMMON, "function ConvertTo-PerplRightSid {", "\nfunction Get-PerplNssmDependOn {")

    HARNESS = """param([string]$Script, [string]$Sid, [string]$Mode, [string]$Entries, [string]$ResolveName, [string]$ResolveSid, [switch]$RunRollback)
$global:Root = Join-Path ([IO.Path]::GetTempPath()) ('perpl-svcright-' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path (Join-Path $global:Root 'System32') -Force
$env:SystemRoot = $global:Root
$env:TEMP = $global:Root
$global:Policy = "[Privilege Rights]`r`nSeServiceLogonRight = " + $Entries + "`r`n"
$global:Configures = 0
$global:Rollbacks = 0
$global:Undo = $null
$global:UndoArgs = $null
function global:Get-LocalUser { param([string]$Name, $ErrorAction)
    if ($ResolveName -and $Name -eq $ResolveName -and $ResolveSid) {
        return [pscustomobject]@{ Name = $Name; SID = [pscustomobject]@{ Value = $ResolveSid } } }
    return $null }
function global:Register-PerplRollback { param($Undo, $UndoArgs)
    $global:Rollbacks++
    $global:Undo = $Undo
    $global:UndoArgs = $UndoArgs }
function global:Invoke-PerplProcess { param($FilePath, $Arguments, $WorkingDirectory, $TimeoutSec)
    $path = [regex]::Match([string]$Arguments, '/cfg "([^"]+)"').Groups[1].Value
    if ([string]$Arguments -like '*/export*') {
        [IO.File]::WriteAllText($path, $global:Policy, [Text.Encoding]::Unicode)
        return }
    if ([string]$Arguments -like '*/configure*') {
        $global:Configures++
        $global:Policy = [IO.File]::ReadAllText($path, [Text.Encoding]::Unicode) } }
. $Script
try {
    $r = Set-PerplServiceLogonRight -Sid $Sid -Mode $Mode
    "RESULT=$($r.result)" } catch { "THROW=$($_.Exception.Message)" }
if ($RunRollback -and $global:Undo) { $ua = $global:UndoArgs; & $global:Undo @ua }
"CONFIGURES=$global:Configures"
"ROLLBACKS=$global:Rollbacks"
"POLICY=" + (($global:Policy -replace "`r`n", "|") -replace "`n", "|")
"""

    def segment(self) -> str:
        path, start, end = self.SPEC
        text = path.read_text(encoding="utf-8-sig")
        self.assertIn(start, text, "в common.psm1 нет помощника права по SID")
        self.assertIn(end, text)
        return text[text.index(start):text.index(end)]

    def run_right(self, entries: str, mode: str = "add", rollback: bool = False) -> str:
        import shutil
        import subprocess
        import tempfile

        pwsh = _pwsh()
        if pwsh is None:
            self.skipTest("pwsh недоступен: живая выдача права не проверяется")
        tmp = Path(tempfile.mkdtemp(prefix="perpl-svcright-"))
        self.addCleanup(lambda: shutil.rmtree(tmp, ignore_errors=True))
        script = tmp / "functions.ps1"
        script.write_text(self.segment(), encoding="utf-8")
        harness = tmp / "harness.ps1"
        harness.write_text(self.HARNESS, encoding="ascii")
        argv = [pwsh, "-NoProfile", "-File", str(harness), "-Script", str(script), "-Sid", self.SID,
                "-Entries", entries, "-ResolveName", self.NAME, "-ResolveSid", self.SID]
        if mode:
            argv += ["-Mode", mode]
        if rollback:
            argv.append("-RunRollback")
        proc = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=120, check=False)
        return proc.stdout + proc.stderr

    def test_absent_right_is_granted_and_the_sid_lands_in_the_policy(self):
        out = self.run_right("")
        self.assertIn("RESULT=added", out, out)
        self.assertIn("ROLLBACKS=1", out, "откат не зарегистрирован: право переживёт падение")
        self.assertIn("*" + self.SID, out, "право не легло в политику: " + out)

    def test_granted_right_is_dropped_by_the_registered_rollback(self):
        out = self.run_right("", rollback=True)
        self.assertIn("RESULT=added", out, out)
        policy = [line for line in out.splitlines() if line.startswith("POLICY=")][0]
        self.assertNotIn("*" + self.SID, policy, "откат не снял выданное право: " + policy)

    def test_right_that_was_already_there_is_left_alone(self):
        out = self.run_right("*" + self.SID)
        self.assertIn("RESULT=already-present", out, out)
        self.assertIn("ROLLBACKS=0", out, "на стоявшее право зарегистрирован откат: снятие унесёт чужое право")
        self.assertIn("CONFIGURES=0", out, "политика переписывалась при уже стоящем праве")

    def test_entry_is_matched_by_sid_not_by_text(self):
        out = self.run_right(self.NAME)
        self.assertIn("RESULT=already-present", out,
                      "имя учётки в политике не узнано по SID: " + out)
        self.assertIn("ROLLBACKS=0", out, out)

    def test_removal_drops_the_right(self):
        out = self.run_right("*" + self.SID, mode="remove")
        self.assertIn("RESULT=removed", out, out)
        policy = [line for line in out.splitlines() if line.startswith("POLICY=")][0]
        self.assertNotIn(self.SID, policy, "снятие не убрало запись: " + policy)
        self.assertIn("ROLLBACKS=0", out, "снятие зарегистрировало откат")

    def test_removal_of_an_absent_right_does_not_rewrite_the_policy(self):
        out = self.run_right("*S-1-5-32-544", mode="remove")
        self.assertIn("RESULT=absent", out, out)
        self.assertIn("CONFIGURES=0", out, "политика переписывалась без права в ней")


class TestSharedRightSidResolution(unittest.TestCase):
    """Сверка записи права по SID — одна реализация на весь установщик.

    Раньше та же логика лежала двумя копиями: ConvertTo-PerplRightSid модуля 01 и
    ConvertTo-PerplRightEntrySid в common.psm1, и копии разошлись — модуль 01 проверял
    форму SID регуляркой, а помощник срезал звёздочку у любой строки. Реализация живёт
    в common, потому что слой common ниже модулей: модуль 01 дот-сорсится в область, где
    common импортирован, и зовёт общую функцию.
    """

    SID = "S-1-5-21-5555555555-6666666666-7777777777-1050"
    NAME = "perpl_svc"
    START = "function ConvertTo-PerplRightSid {"
    END = "\nfunction Set-PerplServiceLogonRight {"

    HARNESS = """param([string]$Script, [string]$Entry, [string]$ResolveName, [string]$ResolveSid)
if ($Entry -eq 'EMPTY') { $Entry = '' }
function global:Get-LocalUser { param([string]$Name, $ErrorAction)
    if ($ResolveName -and $Name -eq $ResolveName -and $ResolveSid) {
        return [pscustomobject]@{ Name = $Name; SID = [pscustomobject]@{ Value = $ResolveSid } } }
    return $null }
. $Script
$r = ConvertTo-PerplRightSid -Entry $Entry
"RESULT=[" + [string]$r + "]"
"ISNULL=" + ($null -eq $r)
"""

    def resolve(self, entry: str) -> str:
        import shutil
        import subprocess
        import tempfile

        pwsh = _pwsh()
        if pwsh is None:
            self.skipTest("pwsh недоступен: общая сверка права по SID живьём не проверяется")
        text = COMMON.read_text(encoding="utf-8-sig")
        self.assertIn(self.START, text, "нет общей сверки записи права по SID")
        self.assertIn(self.END, text)
        tmp = Path(tempfile.mkdtemp(prefix="perpl-shared-sid-"))
        self.addCleanup(lambda: shutil.rmtree(tmp, ignore_errors=True))
        script = tmp / "shared.ps1"
        script.write_text(text[text.index(self.START):text.index(self.END)], encoding="utf-8")
        harness = tmp / "harness.ps1"
        harness.write_text(self.HARNESS, encoding="ascii")
        proc = subprocess.run(
            [pwsh, "-NoProfile", "-File", str(harness), "-Script", str(script), "-Entry", entry,
             "-ResolveName", self.NAME, "-ResolveSid", self.SID],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, check=False,
        )
        return proc.stdout + proc.stderr

    def test_one_implementation_for_the_whole_installer(self):
        shared = COMMON.read_text(encoding="utf-8-sig")
        self.assertEqual(shared.count(self.START), 1, "в common.psm1 не одна сверка записи права по SID")
        self.assertNotIn("function ConvertTo-PerplRightEntrySid {", shared,
                         "вторая копия сверки права вернулась под старым именем")
        accounts = (MODULES / "01-accounts.ps1").read_text(encoding="utf-8-sig")
        self.assertNotIn(self.START, accounts, "копия сверки права вернулась в модуль 01")
        self.assertIn("Invoke-PerplUserRightPolicy -Right 'SeBatchLogonRight' -Sid $Sid -Mode $Mode", accounts,
                      "модуль 01 не зовёт общий цикл права, а своей сверки записи у него больше нет")

    def test_shared_function_is_exported(self):
        shared = COMMON.read_text(encoding="utf-8-sig")
        self.assertIn("ConvertTo-PerplRightSid", shared.split("Export-ModuleMember -Function")[1],
                      "общая сверка права не экспортирована: модулю 01 она недоступна")

    def test_starred_sid_loses_only_the_star(self):
        out = self.resolve("*S-1-5-18")
        self.assertIn("RESULT=[S-1-5-18]", out, out)

    def test_plain_sid_stays_as_it_is(self):
        out = self.resolve("S-1-5-18")
        self.assertIn("RESULT=[S-1-5-18]", out, out)

    def test_local_name_resolves_through_the_local_sam(self):
        out = self.resolve(self.NAME)
        self.assertIn("RESULT=[" + self.SID + "]", out, out)

    def test_starred_text_that_is_not_a_sid_stays_unresolved(self):
        # Копии разошлись именно здесь: помощник common срезал звёздочку у любой строки.
        out = self.resolve("*" + self.NAME)
        self.assertIn("RESULT=[]", out, out)
        self.assertIn("ISNULL=True", out, out)

    def test_unresolved_name_gives_nothing(self):
        out = self.resolve("ghost_user")
        self.assertIn("RESULT=[]", out, out)
        self.assertIn("ISNULL=True", out, out)

    def test_empty_entry_gives_nothing(self):
        out = self.resolve("EMPTY")
        self.assertIn("RESULT=[]", out, out)
        self.assertIn("ISNULL=True", out, out)


class TestAclRemovalBySid(unittest.TestCase):
    """ACE учётки снимаются по SID через .NET до удаления учётки (живой факт 8r5).

    icacls /remove:g по SID уже удалённой учётки возвращает 1332 и ничего не снимает;
    снятие через .NET по SID сработало (код 0, контрольный листинг — 0 записей SID).
    """

    def acl_block(self) -> str:
        t = COMMON.read_text(encoding="utf-8-sig")
        self.assertIn("function Remove-PerplAclSid {", t, "нет снятия ACE учётки по SID")
        return t.split("function Remove-PerplAclSid {", 1)[1].split("\nfunction ", 1)[0]

    def test_removal_goes_through_net_not_icacls(self):
        block = self.acl_block()
        self.assertIn("RemoveAccessRuleSpecific($ace)", block, "ACE не снимается .NET-механизмом")
        self.assertIn("Set-Acl -LiteralPath $Path -AclObject $acl", block, "список доступа не записывается")
        code = "\n".join(line for line in block.splitlines() if not line.strip().startswith("#"))
        self.assertNotIn("/remove:g", code, "снятие через icacls /remove:g по SID не работает")
        self.assertIn("1332", block, "живой факт про 1332 не зафиксирован в коде")

    def test_removal_matches_by_sid_and_checks_the_result(self):
        block = self.acl_block()
        self.assertIn("if ($aceSid -ne $Sid) { continue }", block, "ACE сверяется не по SID")
        self.assertIn("$left = 0", block, "нет контрольного листинга после снятия")
        self.assertIn("acl-removal", block, "остаток SID не попадает в журнал")

    def test_no_installer_code_removes_aces_by_name(self):
        self.assertIn("function Remove-PerplAclSid {", COMMON.read_text(encoding="utf-8-sig"),
                      "в установщике нет снятия ACE по SID")
        for path in sorted((ROOT / "installer").rglob("*.ps1")) + sorted((ROOT / "installer").rglob("*.psm1")):
            text = path.read_text(encoding="utf-8-sig")
            code = "\n".join(line for line in text.splitlines() if not line.strip().startswith("#"))
            self.assertNotIn("/remove:g", code,
                             "снятие ACE через icacls /remove:g не работает по SID в " + path.name)

    def test_module_06_registers_removal_of_its_grants_before_initdb(self):
        t = module_text("06-agentsecrets.ps1")
        call = ("Register-PerplRollback -Undo { param($sid, $paths) foreach ($p in ($paths -split '\\|')) "
                "{ $null = Remove-PerplAclSid -Path $p -Sid $sid } }")
        self.assertIn(call, t, "откат модуля 06 не снимает выданные ACE")
        self.assertLess(t.index(call), t.index("Initialize-PerplPostgresData -PgBin"),
                        "снятие ACE регистрируется после initdb")
        self.assertLess(t.index("$null = Invoke-PerplProcess -FilePath $icacls -Arguments ('\"' + (Split-Path $logFile) + '\" /grant"),
                        t.index(call), "снятие ACE регистрируется раньше, чем ACE выданы")


class TestProfileRightsBySid(unittest.TestCase):
    r"""Права служебных учёток на профиль хранилища выдаются по SID (дефект D10).

    Живой факт 26.12: движок не стартовал, пока perpl_eng не получил права на
    C:\Users\pplx_svc\.cache, а установщик не выдавал прав вовсе. Набор прав минимальный,
    источник — живой laptop_2: движку Modify на .cache, .config и .local профиля
    хранилища, мосту — на AppData\Local\opencode-mcp. Прав на корень профиля у служебных
    учёток нет: каталоги создаются заранее, права наследуются вниз.
    """

    def grant_block(self) -> str:
        t = COMMON.read_text(encoding="utf-8-sig")
        self.assertIn("function Grant-PerplAclSid {", t, "в установщике нет выдачи прав по SID")
        return t.split("function Grant-PerplAclSid {", 1)[1].split("\nfunction ", 1)[0]

    def test_helper_grants_by_sid_with_downward_inheritance(self):
        block = self.grant_block()
        self.assertIn("$Sid = Get-PerplAccountSid -Account $Account", block, "права выдаются не по SID")
        self.assertIn("New-Object System.Security.Principal.SecurityIdentifier($Sid)", block,
                      "ACE строится не по SID")
        self.assertIn("'ContainerInherit, ObjectInherit'", block, "права не наследуются вниз")
        self.assertIn("Set-Acl -LiteralPath $Path -AclObject $acl", block, "ACL не записывается")
        self.assertNotIn("icacls", block, "права выдаются через icacls, а не по SID")

    def test_helper_refuses_an_unresolved_account_and_a_missing_folder(self):
        block = self.grant_block()
        self.assertIn("SID учётки ' + $Account + ' не разрешился", block,
                      "нераспознанная учётка не даёт отказа")
        self.assertIn("каталога ' + $Path + ' нет", block, "отсутствие каталога не даёт отказа")

    def test_helper_registers_removal_and_reads_the_acl_back(self):
        block = self.grant_block()
        self.assertIn("Register-PerplRollback -Undo { param($p, $s) $null = Remove-PerplAclSid -Path $p -Sid $s }",
                      block, "выданное право не снимается откатом")
        self.assertIn("state = 'present'", block,
                      "уже стоящая запись того же SID не отличима от выданной")
        self.assertIn("контрольное чтение ACL", block, "выдача не проверяется обратным чтением ACL")

    def test_helper_is_exported(self):
        t = COMMON.read_text(encoding="utf-8-sig")
        self.assertIn("Grant-PerplAclSid", t.split("Export-ModuleMember -Function")[1],
                      "выдача прав не экспортирована: шаги её не увидят")

    def test_engine_creates_folders_grants_rights_and_only_then_starts(self):
        t = module_text("09-engine.ps1")
        self.assertIn("foreach ($rel in @('.cache', '.config', '.local'))", t,
                      "движку не выданы права на каталоги профиля хранилища")
        self.assertIn("Grant-PerplAclSid -Path $dir -Account $acct -Rights 'Modify'", t,
                      "права движку выдаются не на каталоги профиля хранилища")
        self.assertLess(t.index("New-Item -ItemType Directory -Path $dir"),
                        t.index("Grant-PerplAclSid -Path $dir"), "права выдаются до создания каталога")
        self.assertLess(t.index("Grant-PerplAclSid -Path $dir"),
                        t.index("$result.started = (Start-PerplService"),
                        "права выдаются после старта службы")
        self.assertNotIn("Grant-PerplAclSid -Path $profile ", t, "права выданы на корень профиля")
        self.assertIn("Источник прав — живой laptop_2, снятие преемника 01.01.2027, только чтение.", t,
                      "источник набора прав не назван")

    def test_bridge_grants_its_own_folder_and_only_then_starts(self):
        t = module_text("09-bridge.ps1")
        self.assertIn("$mcpData = Join-Path $profile 'AppData\\Local\\opencode-mcp'", t,
                      "каталог моста не берётся из профиля хранилища")
        self.assertIn("Grant-PerplAclSid -Path $mcpData -Account $acct -Rights 'Modify'", t,
                      "мосту не выдано право на его каталог в профиле хранилища")
        self.assertLess(t.index("New-Item -ItemType Directory -Path $mcpData"),
                        t.index("Grant-PerplAclSid -Path $mcpData"), "право выдаётся до создания каталога")
        self.assertLess(t.index("Grant-PerplAclSid -Path $mcpData"),
                        t.index("$result.started = (Start-PerplService"),
                        "право выдаётся после старта службы")
        self.assertNotIn("Grant-PerplAclSid -Path $profile ", t, "права выданы на корень профиля")
        self.assertIn("Источник прав — живой laptop_2, снятие преемника 01.01.2027, только чтение.", t,
                      "источник набора прав не назван")

    def test_bridge_tells_the_truth_about_installing_its_runtime_parts(self):
        t = module_text("09-bridge.ps1")
        code = "\n".join(line for line in t.splitlines() if not line.strip().startswith("#"))
        self.assertNotIn("the manifest has no entry for it", code,
                         "текст ошибки говорит, что пина в манифесте нет")
        self.assertNotIn("the manifest does not pin", t,
                         "шапка говорит, что части не пинятся манифестом")
        self.assertIn("step 2 of this module installs it at place from the pinned input of the manifest", code,
                      "текст ошибки не говорит, что часть ставит сам модуль")
        self.assertIn("step 3 of this module installs it at place from the pinned input of the manifest", code,
                      "текст ошибки не говорит, что часть ставит сам модуль")


class TestProfileRightsLive(unittest.TestCase):
    """Живой отказ выдачи прав, когда имя учётки не разрешилось в SID (дефект D10)."""

    def test_grant_refuses_an_account_that_does_not_resolve(self):
        import subprocess
        import tempfile

        pwsh = _pwsh()
        if pwsh is None:
            self.skipTest("pwsh недоступен: живой отказ выдачи прав не проверяется")
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            target = tmp / "cache"
            target.mkdir()
            script = tmp / "grant.ps1"
            script.write_text(
                "$ErrorActionPreference = 'Stop'\n"
                f"Import-Module '{COMMON}' -Force\n"
                f"try {{ Grant-PerplAclSid -Path '{target}' -Account 'perpl_no_such_account' -Rights 'Modify' }}\n"
                "catch { Write-Output ('REFUSED=' + $_.Exception.Message); exit 0 }\n"
                "Write-Output 'REFUSED=none'\n",
                encoding="utf-8",
            )
            proc = subprocess.run(
                [pwsh, "-NoProfile", "-File", str(script)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
                check=False,
            )
            still_there = target.exists()
        out = proc.stdout + proc.stderr
        self.assertIn("не разрешился", out, "права выданы по нераспознанному имени: " + out)
        self.assertTrue(still_there, "каталог тронут при отказе: " + out)


class TestAccountRollbackProfile(unittest.TestCase):
    """Откат учётки снимает и профиль, созданный установкой (живой факт 8r5).

    Откат 01-accounts удалял только учётку: после initdb каждый откат оставлял
    загруженный куст HKU\\<SID> и папку профиля, профиль pplx_svc того прогона
    снять не удалось, reg unload возвращал 1.
    """

    def profile_block(self) -> str:
        t = COMMON.read_text(encoding="utf-8-sig")
        self.assertIn("function Remove-PerplAccountProfile {", t, "нет снятия профиля в откате")
        return t.split("function Remove-PerplAccountProfile {", 1)[1].split("\nfunction ", 1)[0]

    def account_block(self) -> str:
        t = COMMON.read_text(encoding="utf-8-sig")
        self.assertIn("function Remove-PerplInstalledAccount {", t, "нет единого снятия учётки в откате")
        return t.split("function Remove-PerplInstalledAccount {", 1)[1].split("\nfunction ", 1)[0]

    def test_hive_state_is_read_before_and_after_the_unload(self):
        block = self.profile_block()
        self.assertIn("foreach ($suffix in @('', '_Classes'))", block, "кусты профиля перебираются не по суффиксам")
        self.assertIn("$hive = 'HKU\\' + $Sid + $suffix", block, "куст профиля не выгружается")
        self.assertIn("$key = 'Registry::HKEY_USERS\\' + $Sid + $suffix", block,
                      "состояние куста не читается через Registry::HKEY_USERS: дефект D13")
        self.assertIn("$loadedBefore = Test-Path -LiteralPath $key", block,
                      "факт загрузки куста до выгрузки не читается")
        self.assertIn("$loadedAfter = Test-Path -LiteralPath $key", block,
                      "факт загрузки куста после выгрузки не читается")
        self.assertLess(block.index("$loadedBefore = Test-Path"), block.index("& $reg unload $hive"),
                        "состояние куста читается после выгрузки")
        self.assertLess(block.index("& $reg unload $hive"), block.index("$loadedAfter = Test-Path"),
                        "состояние куста читается до выгрузки")
        self.assertIn("loaded_before = [bool]$loadedBefore; code = $code; loaded_after = [bool]$loadedAfter", block,
                      "исходы выгрузки куста не попадают в журнал")
        self.assertLess(block.index("reg.exe"), block.index("ProfileList\\' + $Sid"))
        self.assertLess(block.index("ProfileList\\' + $Sid"), block.index("Remove-Item -LiteralPath $prof"),
                        "каталог профиля снимается раньше записи реестра")

    def test_hive_state_is_not_read_through_the_hku_drive(self):
        t = COMMON.read_text(encoding="utf-8-sig")
        self.assertNotIn("HKU:\\", t,
                         "обращение к диску HKU: в модуле: такого диска в PowerShell по умолчанию нет, "
                         "Test-Path по нему даёт False всегда, и занятый куст вживую не виден: дефект D13")
        self.assertIn("'Registry::HKEY_USERS\\'", t,
                      "факт загрузки куста не читается через Registry::HKEY_USERS: дефект D13")

    def test_profile_removal_is_not_silent(self):
        block = self.profile_block()
        self.assertIn("profile-rollback", block, "неудача снятия профиля не попадает в журнал")

    def test_account_removal_has_no_pre_existing_profile_flag(self):
        block = self.account_block()
        self.assertIn("if ($sid) { Remove-PerplAccountProfile -Sid $sid -Name $Name }", block,
                      "профиль созданной учётки снимается не всегда: дефект D11")
        self.assertNotIn("HadProfile", block, "флаг «профиль был до установки» остался: дефект D11")

    def test_profile_folder_comes_from_the_profile_list_record(self):
        block = self.profile_block()
        self.assertIn("$prof = Get-PerplProfilePath -Sid $Sid", block,
                      "каталог профиля не берётся из ProfileImagePath записи ProfileList: дефект D11")
        self.assertNotIn("Join-Path (Join-Path $env:SystemDrive 'Users') $Name", block,
                         "каталог профиля собирается из имени учётки: дефект D11")
        self.assertLess(block.index("$prof = Get-PerplProfilePath"), block.index("& $reg delete"),
                        "путь профиля читается после снятия записи ProfileList")

    def test_busy_hive_keeps_the_profile_list_record(self):
        block = self.profile_block()
        self.assertIn("if ($busy) {", block, "занятый куст не останавливает снятие записи ProfileList")
        self.assertIn("profilelist = 'kept'", block, "остаток записи ProfileList не фиксируется явно")
        self.assertLess(block.index("if ($busy) {"), block.index("& $reg delete"),
                        "запись ProfileList снимается даже при занятом кусте: дефект D12")
        self.assertIn("state = 'busy'", block, "занятый куст не отражён в возврате снятия профиля")

    def test_profile_goes_before_the_account(self):
        block = self.account_block()
        self.assertLess(block.index("Remove-PerplAccountProfile -Sid $sid -Name $Name"),
                        block.index("Remove-LocalUser -Name $Name"),
                        "учётка удаляется раньше профиля: профиль остаётся без владельца")

    def test_accounts_rollback_does_not_guess_the_profile_by_folder(self):
        t = module_text("01-accounts.ps1")
        call = "Register-PerplRollback -Undo { param($a) Remove-PerplInstalledAccount -Name $a } -UndoArgs @($name)"
        self.assertIn(call, t, "откат учётки не снимает профиль")
        self.assertNotIn("$hadProfile", t, "догадка о профиле по папке осталась: дефект D11")
        self.assertNotIn("Join-Path (Join-Path $env:SystemDrive 'Users') $name", t,
                         "признак профиля снимается по папке: дефект D11")


class TestAccountRollbackProfileLive(unittest.TestCase):
    """Живой прогон снятия учётки в откате на подставном reg.exe.

    reg.exe подменён скриптом, который пишет вызовы в журнал; каталоги профиля живут в
    подставном SystemDrive. Реестра на прогоне нет, поэтому путь профиля и состояние
    кустов подменяются в области модуля. Проверяется порядок куст → запись ProfileList →
    каталог → учётка, поведение при занятом кусте (дефект D12) и то, что каталог берётся
    из записи ProfileList, а не из имени учётки (дефект D11).
    """

    SID = "S-1-5-21-4444444444-5555555555-6666666666-1041"
    NAME = "pplx_svc"

    def _run(self, busy: bool, record: bool = True) -> str:
        import subprocess
        import tempfile

        pwsh = _pwsh()
        if pwsh is None:
            self.skipTest("pwsh недоступен: живой откат учётки не проверяется")
        if os.name != "posix":
            self.skipTest("подставной reg.exe — скрипт python: живая проверка только на posix")
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            fake = tmp / "fake"
            fake.mkdir()
            log = tmp / "calls.log"
            log.write_text("", encoding="utf-8")
            journal = tmp / "journal.log"
            journal.write_text("", encoding="utf-8")
            (fake / "System32").mkdir()
            reg = fake / "System32" / "reg.exe"
            reg.write_text(
                "#!/usr/bin/env python3\n"
                "import os, sys\n"
                "with open(os.environ['PERPL_TEST_LOG'], 'a', encoding='utf-8') as f:\n"
                "    f.write('reg ' + ' '.join(sys.argv[1:]) + '\\n')\n"
                "sys.exit(0)\n",
                encoding="utf-8",
            )
            reg.chmod(0o755)
            body = (
                "$ErrorActionPreference = 'Stop'\n"
                f"Import-Module '{COMMON}' -Force\n"
                f"$mod = @(Get-Module | Where-Object {{ $_.Path -eq '{COMMON}' }})[0]\n"
                f"$env:SystemRoot = '{fake}'\n"
                f"$env:SystemDrive = '{fake}'\n"
                f"$env:PERPL_TEST_LOG = '{log}'\n"
                f"$env:PERPL_TEST_JOURNAL = '{journal}'\n"
                f"$env:PERPL_TEST_HIVE = '{'1' if busy else '0'}'\n"
                f"$env:PERPL_TEST_RECORD = '{'1' if record else '0'}'\n"
                "$prof = Join-Path (Join-Path $env:SystemDrive 'Users') '" + self.NAME + ".FOK-AI'\n"
                "$guess = Join-Path (Join-Path $env:SystemDrive 'Users') '" + self.NAME + "'\n"
                "$null = New-Item -ItemType Directory -Path $prof -Force\n"
                "$null = New-Item -ItemType Directory -Path $guess -Force\n"
                "$env:PERPL_TEST_PROFILE = $(if ($env:PERPL_TEST_RECORD -eq '1') { $prof } else { '' })\n"
                "& $mod {\n"
                "    $script:JournalPath = $env:PERPL_TEST_JOURNAL\n"
                "    function script:Get-PerplProfilePath { param([string]$Account, [string]$Sid) return [string]$env:PERPL_TEST_PROFILE }\n"
                "    function script:Test-Path {\n"
                "        param([string]$LiteralPath)\n"
                "        if ($LiteralPath -like 'Registry::HKEY_USERS\\*') { return ($env:PERPL_TEST_HIVE -eq '1') }\n"
                "        return Microsoft.PowerShell.Management\\Test-Path -LiteralPath $LiteralPath\n"
                "    }\n"
                "}\n"
                "function global:Get-LocalUser { param([string]$Name, $ErrorAction)\n"
                "    return [pscustomobject]@{ Name = $Name; SID = [pscustomobject]@{ Value = '" + self.SID + "' } } }\n"
                "function global:Remove-LocalUser { param([string]$Name, $ErrorAction)\n"
                "    Add-Content -Path $env:PERPL_TEST_LOG -Value ('account ' + $Name) }\n"
                f"$null = Remove-PerplInstalledAccount -Name '{self.NAME}'\n"
                "Write-Output ('PROFILE_EXISTS=' + (Test-Path -LiteralPath $prof))\n"
                "Write-Output ('GUESS_EXISTS=' + (Test-Path -LiteralPath $guess))\n"
            )
            script = tmp / "rollback.ps1"
            script.write_text(body, encoding="utf-8")
            env = dict(os.environ)
            env["PERPL_TEST_LOG"] = str(log)
            proc = subprocess.run(
                [pwsh, "-NoProfile", "-File", str(script)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
                check=False,
                env=env,
            )
            calls = log.read_text(encoding="utf-8").splitlines()
            journal_text = journal.read_text(encoding="utf-8")
        return (proc.stdout + proc.stderr) + "|CALLS=" + ";".join(calls) + "|JOURNAL=" + journal_text

    def test_hive_registry_and_record_folder_go_before_the_account(self):
        out = self._run(False)
        self.assertIn("PROFILE_EXISTS=False", out, "каталог профиля из записи ProfileList не снят: " + out)
        self.assertIn("GUESS_EXISTS=True", out, "снят каталог, собранный из имени учётки: дефект D11: " + out)
        calls = out.split("|CALLS=")[1].split("|JOURNAL=")[0]
        self.assertIn("reg unload HKU\\" + self.SID, calls, "куст профиля не выгружен: " + out)
        self.assertIn("reg unload HKU\\" + self.SID + "_Classes", calls, "куст _Classes не выгружен: " + out)
        self.assertIn("ProfileList\\" + self.SID, calls, "запись ProfileList не снята: " + out)
        self.assertLess(calls.index("reg unload HKU\\" + self.SID), calls.index("ProfileList\\" + self.SID),
                        "запись реестра снимается раньше выгрузки куста: " + out)
        self.assertTrue(calls.rstrip(";").endswith("account " + self.NAME),
                        "учётка удаляется не последней: " + out)
        journal = out.split("|JOURNAL=")[1]
        self.assertIn('"loaded_before":false', journal, "факт загрузки куста до выгрузки не записан: " + out)
        self.assertIn('"loaded_after":false', journal, "факт загрузки куста после выгрузки не записан: " + out)
        self.assertNotIn("busy", journal, "снятие профиля записало занятый куст без причины: " + out)

    def test_busy_hive_keeps_the_record_and_reports_the_leftover(self):
        out = self._run(True)
        self.assertIn("PROFILE_EXISTS=True", out, "занятый профиль снят: " + out)
        calls = out.split("|CALLS=")[1].split("|JOURNAL=")[0]
        self.assertNotIn("ProfileList", calls,
                         "запись ProfileList снята молча при занятом кусте: дефект D12: " + out)
        self.assertTrue(calls.rstrip(";").endswith("account " + self.NAME), "учётка не снята: " + out)
        journal = out.split("|JOURNAL=")[1]
        self.assertIn('"state":"busy"', journal, "остаток не зафиксирован в журнале: " + out)
        self.assertIn('"profilelist":"kept"', journal, "судьба записи ProfileList не записана: " + out)

    def test_absent_record_leaves_both_folders_alone(self):
        out = self._run(False, record=False)
        self.assertIn("PROFILE_EXISTS=True", out, "каталог снят без записи ProfileList: дефект D11: " + out)
        self.assertIn("GUESS_EXISTS=True", out, "каталог снят по имени учётки: дефект D11: " + out)


class TestProfilePathBySid(unittest.TestCase):
    """Путь профиля служебной учётки — факт узла, а не значение конфигурации (дефект D9).

    Живые факты чистки после 8r5: профиль pplx_svc, созданный заданием initdb, Windows не
    выгружает и не даёт удалить без перезагрузки, а повторная установка с новым SID
    получает суффиксное имя каталога (pplx_svc.FOK-AI по прецеденту perpl_probe.FOK-AI на
    этом узле). Фактический каталог лежит в ProfileList по SID как ProfileImagePath,
    поэтому код обязан спрашивать реестр, а не собирать C:\\Users\\<имя>.
    """

    def helper_block(self) -> str:
        t = COMMON.read_text(encoding="utf-8-sig")
        self.assertIn("function Get-PerplProfilePath {", t, "нет функции разрешения профиля по SID")
        return t.split("function Get-PerplProfilePath {", 1)[1].split("\nfunction ", 1)[0]

    def test_helper_reads_profile_list_by_sid(self):
        block = self.helper_block()
        self.assertIn(
            "'HKLM:\\SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\ProfileList\\' + $Sid",
            block,
            "путь профиля не берётся из ProfileList по SID",
        )
        self.assertIn("-Name 'ProfileImagePath'", block, "ProfileImagePath не читается")
        self.assertIn(
            "[Environment]::ExpandEnvironmentVariables($raw)",
            block,
            "значение REG_EXPAND_SZ не разворачивается переменными среды",
        )

    def test_helper_does_not_build_the_path_from_the_account_name(self):
        block = self.helper_block()
        self.assertNotIn("'C:\\Users'", block, "путь профиля собирается из имени учётки: это и есть дефект D9")
        self.assertNotIn("Join-Path", block, "путь профиля собирается из имени учётки: это и есть дефект D9")

    def test_helper_is_exported(self):
        t = COMMON.read_text(encoding="utf-8-sig")
        self.assertIn("Get-PerplProfilePath", t.split("Export-ModuleMember -Function")[1],
                      "функция разрешения профиля не экспортирована: снятие установки её не увидит")

    def test_engine_and_bridge_resolve_the_vault_profile(self):
        for name in ("09-engine.ps1", "09-bridge.ps1"):
            t = module_text(name)
            self.assertIn("Get-PerplProfilePath -Account $vaultAccount", t,
                          "профиль не разрешается по SID в " + name)
            self.assertIn("$vaultAccount = [string]$vaultSvc.account", t,
                          "учётка хранилища не берётся из конфигурации в " + name)

    def test_engine_and_bridge_have_no_hardcoded_profile_path(self):
        for name in ("09-engine.ps1", "09-bridge.ps1"):
            t = module_text(name)
            code = "\n".join(line for line in t.splitlines() if not line.strip().startswith("#"))
            self.assertNotIn("C:\\Users\\pplx_svc", code, "зашитый путь профиля в коде " + name)

    def test_missing_profile_record_stops_the_three_consumers(self):
        for name in ("09-engine.ps1", "09-bridge.ps1", "06-agentsecrets.ps1"):
            t = module_text(name)
            self.assertIn("is absent in ProfileList", t,
                          "нет явного отказа при отсутствии записи профиля в " + name)
            self.assertIn("does not guess with C:\\Users\\<name>", t,
                          "нет отказа от догадки по имени учётки в " + name)

    def test_keychain_environment_is_taken_from_profile_list(self):
        t = module_text("06-agentsecrets.ps1")
        self.assertIn("Get-PerplProfilePath -Account $acct", t,
                      "окружение Keychain не берёт профиль по SID")
        for line in (
            "$literal['USERPROFILE'] = $prof",
            "$literal['HOME'] = $prof",
            "$literal['APPDATA'] = ($prof + '\\AppData\\Roaming')",
            "$literal['LOCALAPPDATA'] = ($prof + '\\AppData\\Local')",
        ):
            self.assertIn(line, t, "окружение Keychain не выставляет " + line)

    def test_uninstall_finds_the_profile_by_sid(self):
        t = (ROOT / "installer" / "fok" / "uninstall-fok.ps1").read_text(encoding="utf-8-sig")
        self.assertIn("Get-PerplProfilePath -Sid $Sid", t, "снятие профиля не ищет его по SID")
        self.assertIn("Remove-PerplUserProfile -Name $n -Sid $svcSid", t,
                      "SID снятой учётки не передаётся в снятие профиля")
        body = t.split("function Remove-PerplUserProfile {", 1)[1].split("\n}", 1)[0]
        self.assertNotIn("Join-Path 'C:\\Users' $Name", body,
                         "снятие профиля ищет каталог по имени папки")

    def test_no_installer_code_carries_the_vault_profile_path(self):
        paths = sorted(list(MODULES.glob("*.ps1")) + [COMMON, ROOT / "installer" / "fok" / "uninstall-fok.ps1"])
        for path in paths:
            text = path.read_text(encoding="utf-8-sig")
            for line in text.splitlines():
                if line.strip().startswith("#"):
                    continue
                self.assertNotIn("C:\\Users\\pplx_svc", line,
                                 "зашитый путь профиля в " + path.name + ": " + line.strip())


class TestProfilePathLive(unittest.TestCase):
    """Живой прогон разрешения профиля: записи нет — пустая строка, а не догадка.

    Настоящий ProfileList на стенде недоступен, поэтому проверяется то, что видно живьём:
    при отсутствии записи функция отдаёт пустую строку и не подставляет C:\\Users\\<имя>.
    Отказ потребителей на пустом значении доказан статически выше: без него установка
    продолжилась бы с путём от прошлого прогона.
    """

    def _run(self, call: str) -> str:
        import subprocess
        import tempfile

        pwsh = _pwsh()
        if pwsh is None:
            self.skipTest("pwsh недоступен: разрешение профиля не проверяется живьём")
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "profile.ps1"
            script.write_text(
                "$ErrorActionPreference = 'Stop'\n"
                f"Import-Module '{COMMON}' -Force\n"
                "try {\n"
                f"  $v = {call}\n"
                "  Write-Output ('RESULT=[' + $v + ']')\n"
                "} catch { Write-Output ('THROW=' + $_.Exception.Message) }\n",
                encoding="utf-8",
            )
            proc = subprocess.run(
                [pwsh, "-NoProfile", "-File", str(script)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
                check=False,
            )
        return proc.stdout + proc.stderr

    def test_absent_account_resolves_to_empty_without_a_guess(self):
        out = self._run("Get-PerplProfilePath -Account 'perpl_no_such_account_d9'")
        self.assertIn("RESULT=[]", out, "записи профиля нет, а функция вернула путь: " + out)

    def test_explicit_sid_without_a_record_resolves_to_empty(self):
        out = self._run("Get-PerplProfilePath -Sid 'S-1-5-21-1111111111-2222222222-3333333333-4444'")
        self.assertIn("RESULT=[]", out, "записи для SID нет, а функция вернула путь: " + out)


class TestSecretsLockComesFromThePackage(unittest.TestCase):
    r"""D42: шаг 07 читал замок требований из КОРНЯ установки.

    Живое следствие (окно 8r6, узел FOK): bootstrap вышел с кодом 1 в 16:56:14
    на шаге 07-secrets со строкой «hashed requirements lock is absent:
    C:\Perpl_onprem\requirements\agentsecrets.txt». В корень requirements
    копирует 12-catalog, а он стоит в порядке установки ПОСЛЕ 07, поэтому на
    чистом узле шаг 07 падал всегда. Правка: 07 читает файл из каталога пакета
    (PERPL_INSTALLER_DIR\requirements\agentsecrets.txt) с той же сверкой размера
    и sha256; порядок модулей не меняется.
    """

    def test_lock_is_read_from_the_package_not_from_the_install_root(self):
        t = module_text("07-secrets.ps1")
        self.assertNotIn("Join-Path $root 'requirements\\agentsecrets.txt'", t,
                         "07 снова читает замок требований из корня установки: "
                         "в корень его копирует 12-catalog, а он идёт после 07")
        self.assertIn("$env:PERPL_INSTALLER_DIR", t,
                      "07 не берёт каталог пакета для замка требований")
        self.assertIn("'requirements\\agentsecrets.txt'", t,
                      "07 не собирает путь к замку требований")

    def test_the_lock_checks_survive_the_move(self):
        t = module_text("07-secrets.ps1")
        for needle in (
            "hashed requirements lock is absent",
            "pin lines without hashes",
            "--hash=sha256 lines",
            "--require-hashes",
        ):
            self.assertIn(needle, t, "проверка замка потерялась при переносе чтения: " + needle)
        lines = [line for line in t.splitlines() if "'requirements\\agentsecrets.txt'" in line]
        self.assertTrue(lines, "путь к замку требований в 07 не собирается")
        for line in lines:
            self.assertIn("$env:PERPL_INSTALLER_DIR", line,
                          "путь к замку требований собран не из каталога пакета: " + line)

    def test_the_missing_lock_message_names_the_package(self):
        t = module_text("07-secrets.ps1")
        lock = t.index("hashed requirements lock is absent")
        window = t[lock:lock + 600]
        self.assertIn("package", window,
                      "сообщение об отсутствии замка не говорит, что файл идёт из пакета")


class TestForeignAccountBlobIsExplained(unittest.TestCase):
    r"""Понятное сообщение, когда DPAPI-блоб защищён другой учётной записью.

    Хранилище state\secrets пишется DPAPI в области текущего пользователя.
    Файлы, оставшиеся от окна под другой учётной записью узла, читаются группой
    Users, но расшифровать их может только та учётная запись, которая их
    создала. Read-PerplSecretValue в этом случае отдавал наружу сырое исключение
    платформы: оператор видел «Key not valid for use in specified state» или
    «Operation is not supported on this platform» и не понимал ни причины, ни
    того, что делать. Правка: отказ расшифровки называется своим сообщением,
    в котором есть имя секрета, путь к файлу, причина и выход из положения.
    """

    def run_probe(self, body: str, root: str) -> str:
        """Живой прогон: функции шага 07 берутся из файла и вызываются как есть."""
        import subprocess
        import tempfile

        pwsh = _pwsh()
        if pwsh is None:
            self.skipTest("pwsh недоступен: живое сообщение о чужом блобе не проверяется")
        module = MODULES / "07-secrets.ps1"
        script = "$ErrorActionPreference = 'Stop'\n"
        script += (
            "$ast = [System.Management.Automation.Language.Parser]::ParseFile("
            f"'{module}', [ref]$null, [ref]$null)\n"
        )
        script += (
            "$fn = $ast.FindAll({ param($n) $n -is "
            "[System.Management.Automation.Language.FunctionDefinitionAst] }, $false)\n"
        )
        script += "foreach ($f in $fn) { . ([scriptblock]::Create($f.Extent.Text)) }\n"
        script += "$script:Root = '" + root.replace("'", "''") + "'\n"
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
            self.fail(f"pwsh вернул {proc.returncode}: {proc.stderr.strip()[:500]}")
        return proc.stdout

    def test_a_blob_from_another_account_is_named_and_explained(self):
        import tempfile

        body = (
            "$name = 'POSTGRES_PASSWORD'\n"
            "$path = Get-PerplSecretPath -Name $name\n"
            "$blob = [Convert]::ToBase64String([byte[]](1,2,3,4,5,6,7,8,9,10))\n"
            "Set-Content -LiteralPath $path -Value $blob -Encoding ascii -NoNewline\n"
            "try {\n"
            "    Read-PerplSecretValue -Name $name | Out-Null\n"
            "    Write-Output 'REFUSED=none'\n"
            "} catch {\n"
            "    Write-Output ('REFUSED=' + $_.Exception.Message)\n"
            "}\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            out = self.run_probe(body, tmp)

        self.assertIn("REFUSED=", out, "проба не дошла до чтения секрета")
        line = [x for x in out.splitlines() if x.startswith("REFUSED=")][0]
        message = line[len("REFUSED="):].strip()
        self.assertNotEqual(message, "none", "чужой блоб прочитан молча: отказа нет")
        self.assertTrue(
            message.startswith("secret POSTGRES_PASSWORD"),
            "сообщение об отказе расшифровки не начинается с имени секрета: " + message,
        )
        self.assertIn("cannot be decrypted", message,
                      "сообщение не говорит, что значение не расшифровано: " + message)
        self.assertIn("POSTGRES_PASSWORD.bin", message,
                      "сообщение не называет файл хранилища: " + message)
        self.assertIn("different Windows account", message,
                      "сообщение не называет причину — другую учётную запись: " + message)
        self.assertIn("delete", message,
                      "сообщение не даёт выхода из положения: " + message)
        self.assertNotIn("Operation is not supported on this platform", message.split("Underlying error:")[0],
                         "вместо объяснения отдан текст платформенного отказа: " + message)


class TestModuleReadOrder(unittest.TestCase):
    r"""Аудит порядка чтения (шаг 2 задания D42/D43): файл из корня установки
    либо создан предыдущим шагом, либо читается из пакета.

    Таблица READ_ORDER — машинный список «читаемый файл → кто его создаёт» по
    модулям 07-13, 90-91. Значения:
      PACKAGE — файл приходит из каталога пакета: его кладёт 12-catalog, поэтому
                читать его можно только на 12-catalog и позже;
      имя модуля — файл создаёт этот модуль, он обязан идти раньше читателя;
      'self' — модуль сам создаёт файл до чтения (каталоги state, logs, bin и
               собственные артефакты шага); это утверждение проверено чтением
               кода при аудите, машинной проверки создания тут нет.
    Покрытие таблицы проверяется тестом: новый литерал чтения из корня без
    записи в таблице краснит набор, а не проходит молча.
    """

    PACKAGE = "PACKAGE"
    ORDER = [
        "00-inventory.ps1", "01-accounts.ps1", "02-python.ps1", "03-node.ps1",
        "04-nssm.ps1", "05-ngrok.ps1", "06-agentsecrets.ps1", "07-secrets.ps1",
        "12-catalog.ps1", "08-prefect.ps1", "09-engine.ps1", "09-bridge.ps1",
        "09-limit.ps1", "10-watchdogs.ps1", "11-tunnel.ps1", "13-profile.ps1",
        "88-vault-project.ps1", "89-vault-seed.ps1",
        "90-acceptance.ps1", "91-acceptance-82.ps1",
    ]
    READ_ORDER = {
        # Пути bin\agentsecrets.exe_3.4.0 и state\ascli шаги хранилища получают из
        # Get-PerplVaultRunContext в common.psm1 (D92), поэтому литералов чтения из
        # корня в самих модулях нет: таблица перечисляет только то, что модуль
        # собирает сам.
        "88-vault-project.ps1": {},
        "89-vault-seed.ps1": {},
        "07-secrets.ps1": {
            r"bin": "self",
            r"bin\opaque-sidecar.exe": "06-agentsecrets.ps1",
            r"logs": "self",
            r"releases\as-server-src\agentsecrets-server-main": "06-agentsecrets.ps1",
            r"releases\as-venv": "self",
            r"releases\nssm\nssm.exe": "04-nssm.ps1",
            r"releases\pgsql\bin\psql.exe": "06-agentsecrets.ps1",
            r"releases\python\python.exe": "02-python.ps1",
            r"state\ascli": "self",
            r"state\backups": "self",
            r"state\secrets": "self",
        },
        "12-catalog.ps1": {
            r"catalog": "PACKAGE",
            r"config": "PACKAGE",
            r"config\opencode.jsonc": "PACKAGE",
        },
        "08-prefect.ps1": {
            r"bin\prefect-vault.cmd": "self",
            r"logs": "self",
            r"prefect.yaml": "PACKAGE",
            r"releases\nssm\nssm.exe": "04-nssm.ps1",
            r"releases\prefect-venv\Scripts\python.exe": "self",
            r"releases\python\python.exe": "02-python.ps1",
            r"state\prefect-home": "self",
            r"tools\prefect-db-schema.py": "PACKAGE",
            r"tools\prefect-deployments.py": "PACKAGE",
        },
        "09-engine.ps1": {
            r"bin\start-opencode.cmd": "self",
            r"logs": "self",
            r"releases\agentsecrets-cli": "self",
            r"releases\nssm\nssm.exe": "04-nssm.ps1",
            r"releases\opencode\opencode.exe": "self",
            r"state\backup": "self",
        },
        "09-bridge.ps1": {
            r"bin\start-mcp-bridge.cmd": "self",
            r"logs": "self",
            r"releases\mcp-proxy-venv": "self",
            r"releases\mcp-proxy-venv\Scripts\mcp-proxy.exe": "self",
            r"releases\nssm\nssm.exe": "04-nssm.ps1",
            r"releases\opencode-mcp": "self",
            r"releases\opencode-mcp\node_modules\opencode-mcp\dist\index.js": "self",
            r"releases\python\python.exe": "02-python.ps1",
            r"state\backup": "self",
        },
        "09-limit.ps1": {
            r"config\limit-params.example.json": "PACKAGE",
            r"config\limit-policy.example.json": "PACKAGE",
            r"config\limiter-watchdog-manifest.example.json": "PACKAGE",
            r"logs": "self",
            r"releases\nssm\nssm.exe": "04-nssm.ps1",
            r"state": "self",
            r"tools\mcp-limit.js": "PACKAGE",
        },
        "10-watchdogs.ps1": {
            r"releases\nssm\nssm.exe": "04-nssm.ps1",
            r"tools": "PACKAGE",
            r"tools\watchdog-fok.ps1": "PACKAGE",
        },
        "11-tunnel.ps1": {
            r"config": "PACKAGE",
            r"config\ngrok-policy.yml": "self",
            r"logs\ngrok-bridge.log": "self",
            r"releases\nssm\nssm.exe": "04-nssm.ps1",
            r"state\ops\fok-ngrok-endpoint.txt": "self",
            r"state\ops\fok-public-endpoint.txt": "self",
            r"tools": "PACKAGE",
            r"tools\ngrok-bridge-policy.yml.template": "PACKAGE",
            r"tools\start-ngrok-bridge-fok.ps1": "PACKAGE",
            r"tools\start-ngrok-fok.ps1": "PACKAGE",
        },
        "13-profile.ps1": {
            r"logs": "self",
            r"releases": "06-agentsecrets.ps1",
            r"state": "07-secrets.ps1",
            r"state\perpl-profil-uzla.json": "self",
            r"state\pgsql-data": "06-agentsecrets.ps1",
            r"state\secrets": "07-secrets.ps1",
        },
        "90-acceptance.ps1": {
            r"catalog": "PACKAGE",
            r"ngrok\ngrok.exe": "05-ngrok.ps1",
            r"releases\nssm\nssm.exe": "04-nssm.ps1",
            r"releases\python\python.exe": "02-python.ps1",
            r"state\ops\fok-ngrok-endpoint.txt": "11-tunnel.ps1",
            r"tools": "PACKAGE",
            r"tools\watchdog-fok.ps1": "PACKAGE",
        },
        "91-acceptance-82.ps1": {
            r"prefect.yaml": "PACKAGE",
            r"releases\as-server-src\agentsecrets-server-main": "06-agentsecrets.ps1",
            r"releases\pgsql\bin\psql.exe": "06-agentsecrets.ps1",
            r"state": "self",
            r"state\ops": "self",
            r"state\prefect-home": "08-prefect.ps1",
            r"tools\prefect-deployments.py": "PACKAGE",
        },
    }

    READ_PATTERN = re.compile(r"Join-Path\s+\(?(\$root|\$script:Root)\)?\s+'([^']+)'")

    def reads(self, name: str) -> set[str]:
        return {literal for _root, literal in self.READ_PATTERN.findall(module_text(name))}

    def test_the_order_table_matches_the_installer(self):
        t = (ROOT / "installer" / "fok" / "install-fok.ps1").read_text(encoding="utf-8-sig")
        found = [m + ".ps1" for m in re.findall(r"'modules\\([0-9A-Za-z\-]+)\.ps1'", t)]
        self.assertEqual(found, self.ORDER,
                         "порядок модулей в установщике разошёлся с таблицей порядка чтения")

    def test_every_read_from_the_root_is_registered(self):
        for name in self.READ_ORDER:
            with self.subTest(module=name):
                self.assertEqual(self.reads(name), set(self.READ_ORDER[name]),
                                 "набор литералов чтения из корня разошёлся с таблицей аудита: " + name)

    def test_package_trees_are_read_only_after_the_catalog_step(self):
        catalog = self.ORDER.index("12-catalog.ps1")
        for name, table in self.READ_ORDER.items():
            position = self.ORDER.index(name)
            for literal, creator in table.items():
                if creator != self.PACKAGE:
                    continue
                with self.subTest(module=name, literal=literal):
                    self.assertGreaterEqual(
                        position, catalog,
                        "модуль читает из корня файл пакета до шага 12-catalog: "
                        + name + " -> " + literal,
                    )

    def test_the_creator_runs_before_the_reader(self):
        for name, table in self.READ_ORDER.items():
            reader = self.ORDER.index(name)
            for literal, creator in table.items():
                if creator in (self.PACKAGE, "self"):
                    continue
                with self.subTest(module=name, literal=literal):
                    self.assertIn(creator, self.ORDER, "создатель вне порядка модулей: " + creator)
                    self.assertLess(
                        self.ORDER.index(creator), reader,
                        "модуль читает файл раньше, чем его создаёт " + creator + ": "
                        + name + " -> " + literal,
                    )


class TestRollbackStopsServiceBeforeRemoval(unittest.TestCase):
    r"""D43: откат удалял службу, не останавливая её.

    Живые следствия на FOK: после «успешного» отката AgentSecretsKeychain
    осталась работать (nssm 2180, keychain-auth 9324), файлы были заняты и не
    удалились, Postgres дважды аварийно завершился во время отката. Причина:
    common.psm1 Register-PerplRollback для nssm remove и 06-agentsecrets.ps1 для
    pg_ctl unregister снимали регистрацию, не останавливая процесс.
    """

    def test_common_has_a_stop_helper_for_removal(self):
        t = COMMON.read_text(encoding="utf-8-sig")
        self.assertIn("function Stop-PerplServiceForRemoval {", t,
                      "в common.psm1 нет помощника остановки службы перед удалением")
        body = t[t.index("function Stop-PerplServiceForRemoval {"):]
        body = body[:body.index("function ", 10)]
        self.assertIn("Stopped", body, "помощник не ждёт статус Stopped")
        self.assertIn("TimeoutSec", body, "у помощника нет таймаута")
        self.assertIn("taskkill", body, "по таймауту нет принудительного снятия процесса")
        self.assertIn("Write-PerplJournal", body, "принудительное снятие не пишется в журнал")
        self.assertIn("forced-stop", body, "журнал не различает принудительную остановку")
        exports = t.split("Export-ModuleMember -Function")[1]
        self.assertIn("Stop-PerplServiceForRemoval", exports,
                      "помощник не экспортирован из модуля")

    def test_the_nssm_undo_stops_the_service_and_checks_the_exit_code(self):
        t = COMMON.read_text(encoding="utf-8-sig")
        lines = [line for line in t.splitlines() if "& $np remove $sn confirm" in line]
        self.assertTrue(lines, "в common.psm1 нет отката nssm remove")
        for line in lines:
            self.assertIn("Stop-PerplServiceForRemoval", line,
                          "откат nssm remove снимает службу без остановки: " + line)
            self.assertIn("$LASTEXITCODE", line,
                          "откат nssm remove не проверяет код возврата: " + line)
            self.assertLess(line.index("Stop-PerplServiceForRemoval"),
                            line.index("& $np remove"),
                            "остановка стоит после удаления службы: " + line)

    def test_the_pg_ctl_undo_stops_the_service_and_checks_the_exit_code(self):
        t = module_text("06-agentsecrets.ps1")
        lines = [line for line in t.splitlines() if "unregister -N" in line]
        self.assertTrue(lines, "в 06-agentsecrets.ps1 нет отката pg_ctl unregister")
        for line in lines:
            self.assertIn("Stop-PerplServiceForRemoval", line,
                          "откат pg_ctl unregister снимает службу без остановки: " + line)
            self.assertIn("$LASTEXITCODE", line,
                          "откат pg_ctl unregister не проверяет код возврата: " + line)
            self.assertLess(line.index("Stop-PerplServiceForRemoval"),
                            line.index("unregister -N"),
                            "остановка стоит после снятия регистрации: " + line)


class TestRollbackErrorsAreNotReportedAsSuccess(unittest.TestCase):
    r"""D43: журнал отката писал result=ok по всем шагам при фактических ошибках.

    Живое следствие: файл .err 12314 байт при «успешном» откате. Причина: код
    отката ловил только исключения, а ненулевой код возврата nssm/pg_ctl
    исключения не даёт; итог отката нигде не считался.
    """

    HARNESS = r"""param([string]$Module)
$text = [IO.File]::ReadAllText($Module)
$start = $text.IndexOf('function Register-PerplRollback {')
$end = $text.IndexOf('function Invoke-PerplStep {')
if ($start -lt 0 -or $end -le $start) { Write-Host 'SEGMENT=MISSING'; exit 2 }
$script:RollbackStack = @()
$script:RollbackFailures = 0
$global:Journal = New-Object System.Collections.ArrayList
function global:Write-PerplJournal { param($Event, $Step, $Data) $null = $global:Journal.Add([string]$Step + ':' + [string]$Data.result) }
. ([scriptblock]::Create($text.Substring($start, $end - $start)))
Register-PerplRollback -Undo { param($x) throw 'undo broke on purpose' } -UndoArgs @('a')
Register-PerplRollback -Undo { param($x) 'fine' } -UndoArgs @('b')
$ret = Invoke-PerplRollbackAll
Write-Host ('SEGMENT=OK')
Write-Host ('RET=' + [string]$ret)
Write-Host ('GETTER=' + [string](Get-PerplRollbackFailureCount))
Write-Host ('JOURNAL=' + ($global:Journal -join ','))
$global:Journal.Clear()
Register-PerplRollback -Undo { param($x) 'fine' } -UndoArgs @('c')
$ret2 = Invoke-PerplRollbackAll
Write-Host ('RET2=' + [string]$ret2)
Write-Host ('JOURNAL2=' + ($global:Journal -join ','))
"""

    def _run(self) -> str:
        import subprocess
        import tempfile

        pwsh = _pwsh()
        if pwsh is None:
            self.skipTest("pwsh недоступен: живая проверка итога отката не идёт")
        tmp = Path(tempfile.mkdtemp(prefix="perpl-rollback-error-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(tmp, ignore_errors=True))
        harness = tmp / "rollback-error.ps1"
        harness.write_text(self.HARNESS, encoding="ascii")
        proc = subprocess.run(
            [pwsh, "-NoProfile", "-NonInteractive", "-File", str(harness), "-Module", str(COMMON)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180,
        )
        return proc.stdout + proc.stderr

    def test_a_failing_undo_is_recorded_as_error_with_a_non_zero_total(self):
        out = self._run()
        self.assertIn("SEGMENT=OK", out, out)
        self.assertIn("JOURNAL=rollback#1:ok,rollback#0:error", out,
                      "упавший откат записан не как error: " + out)
        self.assertIn("RET=1", out, "итог отката не вернул число упавших шагов: " + out)
        self.assertIn("GETTER=1", out, "счётчик упавших откатов не выставлен: " + out)

    def test_a_clean_rollback_stays_zero_and_quiet(self):
        out = self._run()
        self.assertIn("RET2=0", out, "успешный откат вернул не ноль: " + out)
        self.assertNotIn("JOURNAL2=summary", out,
                         "успешный откат пишет итоговую запись об ошибке: " + out)
        exports = COMMON.read_text(encoding="utf-8-sig").split("Export-ModuleMember -Function")[1]
        self.assertIn("Get-PerplRollbackFailureCount", exports,
                      "счётчик упавших откатов не экспортирован из модуля")

    def test_the_installer_reports_an_incomplete_rollback_to_the_operator(self):
        t = (ROOT / "installer" / "fok" / "install-fok.ps1").read_text(encoding="utf-8-sig")
        self.assertIn("Get-PerplRollbackFailureCount", t,
                      "установщик не спрашивает итог отката")
        self.assertIn("Откат неполный", t,
                      "неполный откат не доходит до оператора и остаётся только в журнале")


class TestVaultCliTaskCommandLineLive(unittest.TestCase):
    """D101: командная строка задания CLI исполняется настоящим cmd.exe.

    Обёртки run.cmd больше нет: профиль, рабочий каталог и перенаправление стоят
    в аргументе задания, звенья соединены &&. Здесь эта строка отдаётся
    cmd.exe тем же способом, каким её получает задание (ProcessStartInfo.Arguments),
    и проверяется живой результат: профиль и каталог доходят до программы, все
    десять значений посева видны программе целиком, код возврата CLI не теряется,
    а сбой cd не запускает CLI с чужим профилем.
    """

    STUB = (
        "@echo off\r\n"
        "echo PROFILE=%USERPROFILE%\r\n"
        "echo HOME=%HOME%\r\n"
        "echo APPDATA=%APPDATA%\r\n"
        "echo LOCALAPPDATA=%LOCALAPPDATA%\r\n"
        "echo CWD=%CD%\r\n"
        "echo ALL=%*\r\n"
        "echo ERRLINE 1>&2\r\n"
        "echo ran > \"%~dp0ran.txt\"\r\n"
        "exit /b {code}\r\n"
    )

    def _pwsh_or_skip(self) -> str:
        if os.name != "nt":
            self.skipTest("проверка идёт только на Windows: нужен настоящий cmd.exe")
        pwsh = _pwsh()
        if pwsh is None:
            self.skipTest("pwsh недоступен: живая проверка командной строки задания не идёт")
        return pwsh

    def _dirs(self, prefix: str) -> tuple[Path, Path, Path]:
        import tempfile

        base = Path(tempfile.mkdtemp(prefix=prefix))
        self.addCleanup(lambda: __import__("shutil").rmtree(base, ignore_errors=True))
        work = base / "perpl vault work"
        profile = base / "perpl vault profile"
        work.mkdir()
        profile.mkdir()
        return base, work, profile

    def _run_argument(self, stub: Path, args: tuple[str, ...], work: Path, profile: Path):
        """Собирает строку задания сборщиком и отдаёт её cmd.exe как задание.

        Возвращает вывод стенда, строку CODE=, stdout и stderr самой программы
        (читаются из своих файлов) и признак того, что программа запускалась.
        """
        import subprocess

        pwsh = self._pwsh_or_skip()
        out_file = work / "cli.out"
        err_file = work / "cli.err"
        marker = stub.parent / "ran.txt"
        for stale in (out_file, err_file, marker):
            if stale.exists():
                stale.unlink()
        quoted = ",".join("'" + a + "'" for a in args)
        script = (
            "$ErrorActionPreference = 'Stop'\n"
            "Import-Module '" + str(COMMON) + "' -Force\n"
            "$arg = New-PerplVaultCliTaskArgument -CliPath '" + str(stub) + "' -Arguments @(" + quoted + ") "
            "-WorkingDirectory '" + str(work) + "' -Profile '" + str(profile) + "' "
            "-StdOutPath '" + str(out_file) + "' -StdErrPath '" + str(err_file) + "'\n"
            "Write-Output ('ARG=' + $arg)\n"
            "$psi = New-Object System.Diagnostics.ProcessStartInfo\n"
            "$psi.FileName = (Join-Path $env:SystemRoot 'System32\\cmd.exe')\n"
            "$psi.Arguments = $arg\n"
            "$psi.UseShellExecute = $false\n"
            "$psi.RedirectStandardOutput = $true\n"
            "$psi.RedirectStandardError = $true\n"
            "$p = [System.Diagnostics.Process]::Start($psi)\n"
            "$p.WaitForExit(120000) | Out-Null\n"
            "Write-Output ('CODE=' + $p.ExitCode)\n"
        )
        probe = work.parent / "probe.ps1"
        probe.write_text(script, encoding="utf-8")
        proc = subprocess.run(
            [pwsh, "-NoProfile", "-NonInteractive", "-File", str(probe)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300,
        )
        out = proc.stdout + proc.stderr
        self.assertIn("ARG=", out, out)
        code = [line for line in out.splitlines() if line.startswith("CODE=")]
        self.assertTrue(code, "стенд не вернул код возврата: " + out)
        stdout_text = out_file.read_text(encoding="utf-8", errors="replace") if out_file.exists() else ""
        stderr_text = err_file.read_text(encoding="utf-8", errors="replace") if err_file.exists() else ""
        return out, code[0], stdout_text, stderr_text, marker.exists()

    def _stub(self, base: Path, code: int) -> Path:
        stub = base / "stub.cmd"
        stub.write_bytes(self.STUB.format(code=code).encode("ascii"))
        return stub

    def test_the_cli_receives_the_profile_the_directory_and_all_ten_values(self) -> None:
        base, work, profile = self._dirs("perpl-vault-live-")
        stub = self._stub(base, 0)
        values = tuple("perpl_key_%02d=value-%02d" % (i, i) for i in range(1, 11))
        out, code, stdout_text, stderr_text, ran = self._run_argument(
            stub, ("secrets", "set") + values, work, profile
        )
        self.assertTrue(ran, "программа не запустилась: " + out)
        self.assertEqual(code, "CODE=0", out)
        self.assertIn("PROFILE=" + str(profile), stdout_text, out)
        self.assertIn("HOME=" + str(profile), stdout_text, out)
        self.assertIn("APPDATA=" + str(profile) + "\\AppData\\Roaming", stdout_text, out)
        self.assertIn("LOCALAPPDATA=" + str(profile) + "\\AppData\\Local", stdout_text, out)
        self.assertIn("CWD=" + str(work), stdout_text, out)
        for value in values:
            self.assertIn(value, stdout_text, "значение не дошло до программы целиком: " + out)
        self.assertIn("ERRLINE", stderr_text, "stderr программы не попал в свой файл: " + out)

    def test_a_non_zero_cli_code_is_the_result_of_the_task(self) -> None:
        base, work, profile = self._dirs("perpl-vault-live-code-")
        stub = self._stub(base, 7)
        out, code, _, _, ran = self._run_argument(stub, ("status",), work, profile)
        self.assertTrue(ran, "программа не запустилась: " + out)
        self.assertEqual(code, "CODE=7", "код возврата CLI не дошёл до результата задания: " + out)

    def test_a_missing_working_directory_does_not_run_the_cli(self) -> None:
        base, work, profile = self._dirs("perpl-vault-live-nodir-")
        stub = self._stub(base, 0)
        missing = work.parent / "perpl vault absent"
        out, code, stdout_text, _, ran = self._run_argument(stub, ("status",), missing, profile)
        self.assertFalse(ran, "CLI запустился без рабочего каталога, то есть с чужим профилем: " + out)
        self.assertNotEqual(code, "CODE=0", out)
        self.assertEqual(stdout_text, "", "у отказа cd есть вывод программы: " + out)

    def test_the_timeout_kills_its_own_tree_and_leaves_a_foreign_same_image_process(self) -> None:
        # Рядом живут службы хранилища с тем же именем образа, поэтому дерево
        # снимается по метке прогона и по PID, а не по имени образа.
        import subprocess
        import tempfile

        pwsh = self._pwsh_or_skip()
        base = Path(tempfile.mkdtemp(prefix="perpl-vault-tree-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(base, ignore_errors=True))
        script = (
            "$ErrorActionPreference = 'Stop'\n"
            "Import-Module '" + str(COMMON) + "' -Force\n"
            "$tag = [guid]::NewGuid().ToString('N')\n"
            "$dir = Join-Path '" + str(base) + "' ('perpl-vault-' + $tag)\n"
            "New-Item -ItemType Directory -Path $dir -Force | Out-Null\n"
            "$ownOut = Join-Path $dir 'out.txt'\n"
            "$own = Start-Process -FilePath (Join-Path $env:SystemRoot 'System32\\cmd.exe') "
            "-ArgumentList ('/c ping -n 60 127.0.0.1 > \"' + $ownOut + '\"') -PassThru\n"
            "$foreign = Start-Process -FilePath (Join-Path $env:SystemRoot 'System32\\cmd.exe') "
            "-ArgumentList '/c ping -n 60 127.0.0.1 > nul' -PassThru\n"
            "Start-Sleep -Seconds 3\n"
            "$tree = Stop-PerplVaultCliProcessTree -Tag $tag\n"
            "Start-Sleep -Seconds 1\n"
            "Write-Output ('TREE=' + (@($tree) -join ','))\n"
            "Write-Output ('OWN_ALIVE=' + [bool](Get-Process -Id $own.Id -ErrorAction SilentlyContinue))\n"
            "Write-Output ('FOREIGN_ALIVE=' + [bool](Get-Process -Id $foreign.Id -ErrorAction SilentlyContinue))\n"
            "try { Stop-Process -Id $foreign.Id -Force -ErrorAction SilentlyContinue } catch { }\n"
        )
        probe = base / "tree.ps1"
        probe.write_text(script, encoding="utf-8")
        proc = subprocess.run(
            [pwsh, "-NoProfile", "-NonInteractive", "-File", str(probe)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300,
        )
        out = proc.stdout + proc.stderr
        self.assertIn("OWN_ALIVE=False", out, "процесс своего задания остался жив: " + out)
        self.assertIn("FOREIGN_ALIVE=True", out,
                      "посторонний процесс с тем же именем образа убит вместе с CLI: " + out)
        tree = [line for line in out.splitlines() if line.startswith("TREE=")]
        self.assertTrue(tree and tree[0] != "TREE=", "дерево своего задания не найдено: " + out)

    def test_the_tree_of_a_dead_root_is_reached_by_the_saved_pid(self) -> None:
        # D102, дефект 1: корень (cmd.exe задания) умирает первым, дочерний процесс
        # CLI с ключом остаётся жив и метки прогона в своей командной строке не
        # имеет. Найти его можно только по запомненному PID корня.
        import subprocess
        import tempfile

        pwsh = self._pwsh_or_skip()
        base = Path(tempfile.mkdtemp(prefix="perpl-vault-deadroot-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(base, ignore_errors=True))
        script = (
            "$ErrorActionPreference = 'Stop'\n"
            "Import-Module '" + str(COMMON) + "' -Force\n"
            "$tag = [guid]::NewGuid().ToString('N')\n"
            "$dir = Join-Path '" + str(base) + "' ('perpl-vault-' + $tag)\n"
            "New-Item -ItemType Directory -Path $dir -Force | Out-Null\n"
            "$ownOut = Join-Path $dir 'out.txt'\n"
            "$root = Start-Process -FilePath (Join-Path $env:SystemRoot 'System32\\cmd.exe') "
            "-ArgumentList ('/c start /b ping -n 60 127.0.0.1 > \"' + $ownOut + '\"') -PassThru\n"
            # Ждём фактического исчезновения cmd.exe, а не фиксированную паузу:
            # третья сторона подтвердила гонку — корень умирал и за 0,3 с, и жил
            # до 5 с. С паузой тест был бы лотереей.
            "$gone = (Get-Date).AddSeconds(60)\n"
            "while ((Get-Date) -lt $gone -and (Get-Process -Id $root.Id -ErrorAction SilentlyContinue)) { Start-Sleep -Milliseconds 200 }\n"
            "$rootAlive = [bool](Get-Process -Id $root.Id -ErrorAction SilentlyContinue)\n"
            "$kidIds = @()\n"
            "$kidGone = (Get-Date).AddSeconds(30)\n"
            "while ($kidIds.Count -eq 0 -and (Get-Date) -lt $kidGone) {\n"
            "    $kidIds = @(Get-CimInstance Win32_Process | Where-Object { [int]$_.ParentProcessId -eq [int]$root.Id } | ForEach-Object { [int]$_.ProcessId })\n"
            "    if ($kidIds.Count -eq 0) { Start-Sleep -Milliseconds 200 }\n"
            "}\n"
            "$tree = Stop-PerplVaultCliProcessTree -Tag $tag -RootPid $root.Id\n"
            "Start-Sleep -Seconds 1\n"
            "$kidAlive = $false\n"
            "foreach ($k in $kidIds) { if (Get-Process -Id $k -ErrorAction SilentlyContinue) { $kidAlive = $true } }\n"
            "Write-Output ('ROOT_ALIVE_BEFORE=' + $rootAlive)\n"
            "Write-Output ('KIDS=' + ($kidIds -join ','))\n"
            "Write-Output ('KID_ALIVE=' + $kidAlive)\n"
            "Write-Output ('TREE=' + (@($tree) -join ','))\n"
        )
        probe = base / "deadroot.ps1"
        probe.write_text(script, encoding="utf-8")
        proc = subprocess.run(
            [pwsh, "-NoProfile", "-NonInteractive", "-File", str(probe)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300,
        )
        out = proc.stdout + proc.stderr
        self.assertIn("ROOT_ALIVE_BEFORE=False", out, "корень не умер к моменту снятия, сценарий не воспроизведён: " + out)
        self.assertNotIn("KIDS=\n", out, "дочерний процесс не найден: сценарий не воспроизведён: " + out)
        self.assertIn("KID_ALIVE=False", out, "дочерний процесс пережил снятие дерева: " + out)

    def test_an_empty_tree_at_the_timeout_is_a_refusal(self) -> None:
        # D102, пункт 3: пустое дерево при таймауте — отказ, а не успех.
        import subprocess
        import tempfile

        pwsh = self._pwsh_or_skip()
        base = Path(tempfile.mkdtemp(prefix="perpl-vault-emptytree-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(base, ignore_errors=True))
        script = (
            "$ErrorActionPreference = 'Stop'\n"
            "Import-Module '" + str(COMMON) + "' -Force\n"
            "$tag = [guid]::NewGuid().ToString('N')\n"
            "try { $null = Stop-PerplVaultCliProcessTree -Tag $tag; Write-Output 'NO-THROW' }\n"
            "catch { Write-Output ('CAUGHT ' + $_.Exception.Message) }\n"
        )
        probe = base / "emptytree.ps1"
        probe.write_text(script, encoding="utf-8")
        proc = subprocess.run(
            [pwsh, "-NoProfile", "-NonInteractive", "-File", str(probe)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
        )
        out = proc.stdout + proc.stderr
        self.assertNotIn("NO-THROW", out, "пустое дерево выдано за успешное снятие: " + out)
        self.assertIn("its stop is not confirmed", out, "пустое дерево не дало отказа: " + out)

class TestVaultCliTaskPreemptionLive(unittest.TestCase):
    """D105: задание закончилось раньше нашего таймаута, а CLI остался жив.

    Дефект А D102, подтверждённый живой пробой третьей стороны: снятие дерева
    стояло только в ветке нашего таймаута, поэтому прерывание задания
    планировщиком оставляло CLI со значениями ключей в аргументах работать молча.
    Здесь проверяется поведение после ЛЮБОГО завершения задания: потомки
    сохранённого корня находятся, снимаются, и прогон отказывает.

    Планировщик подменён: у учётной записи прогона в CI нет пароля, поэтому
    регистрация, старт и отчёт о задании заданы функциями стенда. Всё остальное
    настоящее — cmd.exe с цепочкой set/cd, метка прогона в путях перенаправления,
    запоминание PID корня, поиск потомков по ParentProcessId и taskkill. Подмена
    только регистрирует факт: задание закончилось с кодом 267014 до нашего
    таймаута, а процесс CLI жив.
    """

    def test_a_task_finished_by_the_scheduler_with_a_live_cli_is_stopped_and_refused(self) -> None:
        import subprocess
        import tempfile

        pwsh = _pwsh()
        if os.name != "nt":
            self.skipTest("проверка идёт только на Windows: нужны настоящие cmd.exe и taskkill")
        if pwsh is None:
            self.skipTest("pwsh недоступен: живая проверка прерывания задания не идёт")
        base = Path(tempfile.mkdtemp(prefix="perpl-vault-preempt-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(base, ignore_errors=True))
        script = (
            "$ErrorActionPreference = 'Stop'\n"
            "Import-Module '" + str(COMMON) + "' -Force\n"
            "Import-Module ScheduledTasks -ErrorAction SilentlyContinue\n"
            "$base = '" + str(base) + "'\n"
            "$root = Join-Path $base 'root'\n"
            "New-Item -ItemType Directory -Path $root -Force | Out-Null\n"
            "$work = Join-Path $base 'work'\n"
            "New-Item -ItemType Directory -Path $work -Force | Out-Null\n"
            "$profile = Join-Path $base 'profile'\n"
            "New-Item -ItemType Directory -Path $profile -Force | Out-Null\n"
            "$cli = Join-Path $base 'cli.cmd'\n"
            "[System.IO.File]::WriteAllText($cli, \"@echo off`r`nping -n 30 127.0.0.1 > nul`r`n\", [System.Text.Encoding]::ASCII)\n"
            "$script:tag = ''\n"
            "$script:argument = ''\n"
            "$script:startedAt = $null\n"
            "$script:killed = $false\n"
            "function Register-ScheduledTask { [CmdletBinding()] param($TaskName, $Action, $Settings, $User, $Password, [switch]$Force)\n"
            "    $script:tag = ($TaskName -replace '^perpl-vault-cli-', '')\n"
            "    $script:argument = $Action.Arguments\n"
            "    $script:startedAt = Get-Date\n"
            "    Write-Host ('REGISTERED ' + $TaskName)\n"
            "    return [pscustomobject]@{ TaskName = $TaskName } }\n"
            "function Start-ScheduledTask { [CmdletBinding()] param($TaskName)\n"
            "    $psi = New-Object System.Diagnostics.ProcessStartInfo\n"
            "    $psi.FileName = (Join-Path $env:SystemRoot 'System32\\cmd.exe')\n"
            "    $psi.Arguments = $script:argument\n"
            "    $psi.UseShellExecute = $false\n"
            "    $null = [System.Diagnostics.Process]::Start($psi)\n"
            "    Write-Output 'STARTED' }\n"
            "function Get-ScheduledTask { [CmdletBinding()] param($TaskName)\n"
            "    if ($script:killed) { return [pscustomobject]@{ State = 'Ready' } }\n"
            "    return [pscustomobject]@{ State = 'Running' } }\n"
            "function Get-ScheduledTaskInfo { [CmdletBinding()] param($TaskName)\n"
            "    if (((Get-Date) - $script:startedAt).TotalSeconds -lt 4) { return [pscustomobject]@{ LastRunTime = $script:startedAt; LastTaskResult = 267009 } }\n"
            "    if (-not $script:killed) {\n"
            "        $marker = 'perpl-vault-' + $script:tag\n"
            "        foreach ($p in @(Get-CimInstance Win32_Process)) {\n"
            "            if ($p.CommandLine -and ([string]$p.CommandLine).Contains($marker)) { Stop-Process -Id ([int]$p.ProcessId) -Force -ErrorAction SilentlyContinue }\n"
            "        }\n"
            "        $script:killed = $true\n"
            "    }\n"
            "    return [pscustomobject]@{ LastRunTime = $script:startedAt; LastTaskResult = 267014 } }\n"
            "function Unregister-ScheduledTask { [CmdletBinding()] param($TaskName, [switch]$Confirm) Write-Output ('UNREGISTERED ' + $TaskName) }\n"
            "function Stop-ScheduledTask { [CmdletBinding()] param($TaskName) Write-Output 'TASK-STOPPED' }\n"
            "try {\n"
            "    $null = Invoke-PerplVaultCli -Root $root -CliPath $cli -Arguments @('status') -WorkingDirectory $work -Profile $profile -Account $env:USERNAME -Password (ConvertTo-SecureString 'x' -AsPlainText -Force) -TimeoutSec 60\n"
            "    Write-Output 'NO-THROW'\n"
            "} catch { Write-Output ('CAUGHT ' + $_.Exception.Message) }\n"
            "Start-Sleep -Seconds 1\n"
            "$left = 0\n"
            "foreach ($p in @(Get-CimInstance Win32_Process)) {\n"
            "    if ($p.CommandLine -and ([string]$p.CommandLine).Contains($cli)) { $left++; Stop-Process -Id ([int]$p.ProcessId) -Force -ErrorAction SilentlyContinue }\n"
            "}\n"
            "Write-Output ('LEFT=' + $left)\n"
        )
        probe = base / "preempt.ps1"
        probe.write_text(script, encoding="utf-8")
        proc = subprocess.run(
            [pwsh, "-NoProfile", "-NonInteractive", "-File", str(probe)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300,
        )
        out = proc.stdout + proc.stderr
        self.assertIn("REGISTERED perpl-vault-cli-", out, "задание не зарегистрировано стендом: " + out)
        self.assertNotIn("TASK-STOPPED", out, "на обычном завершении задания звалась остановка задания: " + out)
        self.assertNotIn("NO-THROW", out,
                         "живой CLI после завершения задания выдан за успешный прогон: " + out)
        self.assertIn("CAUGHT vault cli: the one-time task finished, but its process tree was still alive",
                      out, "живой потомок после завершения задания не дал отказа: " + out)
        self.assertIn("LEFT=0", out, "процесс CLI пережил прогон: " + out)
