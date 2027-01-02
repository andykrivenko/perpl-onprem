"""Копия данных перед снятием стека: без неё удаление не выполняется.

Находка аудита, раздел 12.1 пункт 2: снятие стирало state\\secrets и
state\\pgsql-data без резервной копии. Здесь проверяется порядок «копия, потом
удаление», полнота копии, права на неё и то, что при неудаче копии источник
остаётся на диске и попадает в проверку чистоты.
"""

import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
UNINSTALL = ROOT / "installer" / "fok" / "uninstall-fok.ps1"
COMMON = ROOT / "installer" / "fok" / "common.psm1"


def text() -> str:
    return UNINSTALL.read_text(encoding="utf-8-sig")


def _ps_string(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _pwsh_path():
    import shutil
    found = shutil.which("pwsh")
    if found:
        return found
    alt = pathlib.Path("/tmp/pwsh/pwsh")
    return str(alt) if alt.exists() else None


def _run_ps(script: str) -> str:
    import subprocess
    import tempfile
    pwsh = _pwsh_path()
    if pwsh is None:
        import pytest
        pytest.skip("pwsh не найден: поведение снятия живьём не проверяется")
    with tempfile.TemporaryDirectory() as td:
        path = pathlib.Path(td) / "proof.ps1"
        try:
            path.write_text(script, encoding="utf-8")
            out = subprocess.run([pwsh, "-NoProfile", "-NonInteractive", "-File", str(path)],
                                 capture_output=True, text=True, timeout=180)
        finally:
            if path.exists():
                path.unlink()
    return (out.stdout or "") + (out.stderr or "")


def test_backup_is_made_before_any_deletion():
    t = text()
    backup_at = t.index("$backupRel = 'state\\backup\\uninstall-' + $stamp")
    dirs_at = t.index("$dirs = @(")
    assert backup_at < dirs_at, "копия обязана идти до списка удаления"
    assert t.index("Copy-Item -LiteralPath $src -Destination $dst -Recurse") < dirs_at


def test_both_data_directories_are_copied():
    t = text()
    assert r"$sources = @('state\secrets', 'state\pgsql-data')" in t


def test_copy_completeness_is_checked():
    t = text()
    assert "$dstCount -lt $srcCount" in t
    assert "копия $rel неполная" in t


def test_backup_access_is_limited_to_system_and_administrators():
    t = text()
    assert "& icacls $backupRoot /inheritance:r /grant:r '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F'" in t
    assert "'*S-1-5-18:(F)'" not in t
    assert "icacls копии данных вернул" in t


def test_backup_acl_precedes_the_copy_and_partial_copy_is_reported():
    t = text()
    acl_at = t.index("& icacls $backupRoot /inheritance:r")
    copy_at = t.index("Copy-Item -LiteralPath $src -Destination $dst -Recurse")
    assert acl_at < copy_at, "права копии ставятся до первого Copy-Item (D86)"
    acl_block = t[acl_at:t.index("foreach ($rel in $present)", acl_at)]
    assert "Remove-Item -LiteralPath $backupRoot" in acl_block, (
        "пустой каталог после отказа icacls убирается, чтобы отчёт не показывал копию"
    )
    assert "частичная копия осталась: $backupRel, файлов $partialFiles" in t
    assert "$backupPartial = $true" in t
    assert "if ($backupRoot -and -not $backupPartial)" in t
    assert "частичная копия данных: " in t


def test_source_is_not_deleted_when_the_copy_failed():
    t = text()
    assert "$backupSkip = $present" in t
    guard_at = t.index("if ($backupSkip -contains $rel) {")
    delete_at = t.index("Remove-Item $p -Recurse -Force -ErrorAction Stop")
    assert guard_at < delete_at, "проверка копии идёт до удаления каталога"
    skip_block = t[guard_at:t.index("continue", guard_at)]
    assert "$dirsRemoved += $rel" in skip_block, "оставленный каталог обязан попасть в проверку чистоты"


def _braced_block(path, start_text):
    """Кусок исходника от строки start_text до закрытия первого блока в нём."""
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    begins = [i for i, ln in enumerate(lines) if ln.strip().startswith(start_text)]
    assert len(begins) == 1, f"не найдено начало {start_text!r}: {begins}"
    depth = 0
    opened = False
    out = []
    for ln in lines[begins[0]:]:
        out.append(ln)
        step = ln.count("{") - ln.count("}")
        depth += step
        if step > 0:
            opened = True
        if opened and depth == 0:
            break
    return "\n".join(out)


def test_postgres_is_stopped_through_the_removal_helper_of_the_rollback():
    # На живой PostgreSQL копия 1563 файлов поднялась под записью, и остановку
    # никто не доказал: в снятии стоял Stop-PerplService, у которого по таймауту
    # только предупреждение, а в откате — Stop-PerplServiceForRemoval (D90).
    t = text()
    loop_at = t.index("foreach ($s in $services) {")
    branch_at = t.index("if ($s -eq 'AgentSecretsPostgres') {", loop_at)
    remove_at = t.index("& $nssmExe remove $s confirm", loop_at)
    assert branch_at < remove_at, "остановка Postgres идёт до снятия регистрации"
    branch = t[branch_at:t.index("} else {", branch_at)]
    assert "Stop-PerplServiceForRemoval -Name $s -TimeoutSec 60" in branch, \
        "Postgres останавливается помощником снятия, как в откате"
    rest = t[t.index("} else {", branch_at):remove_at]
    assert "Stop-PerplService -Name $s -TimeoutSec 60" in rest, "остальные службы как раньше"


def test_a_live_database_blocks_the_copy_and_the_deletion():
    # Пока Postgres не Stopped, его каталог не копируется и не удаляется:
    # копия под записью копией не является. Отказ звучит предупреждением, и
    # снятие отвечает кодом (D90).
    t = text()
    guard = _braced_block(UNINSTALL, "$pgLeft = $false")
    assert "не остановлена (статус: $($pgService.Status))" in guard, "отказ не назван"
    assert "$exitCode = 2" in guard, "отказ не даёт кода"
    guard_at = t.index("$pgLeft = $false")
    assert guard_at < t.index("$sources = @('state\\secrets', 'state\\pgsql-data')"), \
        "проверка службы идёт до копии"
    for state, expected in (("Running", "True"), ("Stopped", "False")):
        script = ("$exitCode = 0\n"
                  "function Get-Service { param($Name, $ErrorAction) "
                  "return [pscustomobject]@{ Status = '" + state + "' } }\n"
                  + guard + "\n"
                  + "'PGLEFT=' + $pgLeft\n"
                  + "'EXIT=' + $exitCode\n")
        out = _run_ps(script)
        lefts = [ln[len("PGLEFT="):] for ln in out.splitlines() if ln.startswith("PGLEFT=")]
        codes = [ln[len("EXIT="):] for ln in out.splitlines() if ln.startswith("EXIT=")]
        assert len(lefts) == 1 and len(codes) == 1, "проверка службы не отработала: " + out[-600:]
        assert lefts[0] == expected, "статус " + state + " разобран неверно: " + out[-600:]
        assert codes[0] == ("2" if expected == "True" else "0"), "код отказа не тот: " + out[-600:]
    assert "$sources = @('state\\secrets')" in t, "каталог живой базы не исключён из копии"
    assert "if ($pgLeft) { $backupSkip = @(@($backupSkip) + @('state\\pgsql-data')) }" in t, \
        "каталог живой базы не исключён из удаления"


def test_previous_dumps_are_not_deleted_when_the_copy_failed():
    # При неудачной копии state\backups с прежними дампами всё равно удалялся:
    # копии нет, а единственное сохранённое уничтожалось (D90).
    t = text()
    guard_at = t.index("if (($rel -eq 'state\\backups') -and (-not $dataCopyOk)) {")
    delete_at = t.index("Remove-Item $p -Recurse -Force -ErrorAction Stop")
    assert guard_at < delete_at, "проверка копии идёт до удаления каталога дампов"
    block = t[guard_at:t.index("continue", guard_at)]
    assert "каталог state\\backups не удаляю" in block, "пропуск не назван"
    assert "$dirsRemoved += $rel" in block, "оставленный каталог обязан попасть в проверку чистоты"


def test_the_dumps_directory_is_kept_only_without_a_copy():
    # Живая проверка самого цикла удаления: без копии state\backups остаётся,
    # с копией — удаляется, а state\backup не трогается никогда.
    import os
    import tempfile
    d = tempfile.mkdtemp()
    def prepare(rel, name):
        path = os.path.join(d, *rel.split("/"))
        os.makedirs(path, exist_ok=True)
        with open(os.path.join(path, name), "w", encoding="utf-8") as f:
            f.write("x")
    for rel, name in (("state/backups", "dump.bin"), ("state/backup", "keep.bin"), ("logs", "run.log")):
        prepare(rel, name)
    loop = _braced_block(UNINSTALL, "$dirs = @(")
    for copied, dumps_exist in (("$false", True), ("$true", False)):
        script = ("$Root = " + _ps_string(d) + "\n"
                  "$KeepState = $false\n"
                  "$dirsRemoved = @()\n"
                  "$backupSkip = @()\n"
                  "$backupKept = $false\n"
                  "$dataCopyOk = " + copied + "\n"
                  + loop + "\n"
                  + "'DUMPS=' + (Test-Path -LiteralPath (Join-Path $Root 'state\\backups'))\n"
                  + "'BACKUP=' + (Test-Path -LiteralPath (Join-Path $Root 'state\\backup'))\n"
                  + "'LOGS=' + (Test-Path -LiteralPath (Join-Path $Root 'logs'))\n"
                  + "'REMOVED=' + ($dirsRemoved -join ',')\n")
        out = _run_ps(script)
        def val(key):
            got = [ln[len(key) + 1:] for ln in out.splitlines() if ln.startswith(key + "=")]
            assert len(got) == 1, "цикл удаления не отработал: " + out[-800:]
            return got[0]
        assert val("DUMPS") == ("True" if dumps_exist else "False"), \
            "каталог дампов при копии " + copied + ": " + out[-800:]
        assert val("BACKUP") == "True", "каталог state\\backup удалён: " + out[-800:]
        assert val("LOGS") == "False", "обычный каталог не удалён: " + out[-800:]
        assert "state\\backups" in val("REMOVED"), "пропущенный каталог не попал в проверку чистоты"
        # Каталоги восстанавливаем для второго прохода: первый мог их удалить.
        for rel, name in (("state/backups", "dump.bin"), ("logs", "run.log")):
            prepare(rel, name)


def test_a_directory_whose_copy_failed_is_kept_and_counted():
    # Поведенческая проверка ветки $backupSkip исполнением самого цикла удаления:
    # каталог, копия которого не получилась, остаётся на диске и попадает в
    # проверку чистоты. Рядом живёт текстовая проверка порядка строк
    # (test_source_is_not_deleted_when_the_copy_failed): она держит место сторожа
    # в исходнике, но ничего не исполняет.
    import os
    import tempfile
    d = tempfile.mkdtemp()
    def prepare(rel, name):
        path = os.path.join(d, *rel.split("/"))
        os.makedirs(path, exist_ok=True)
        with open(os.path.join(path, name), "w", encoding="utf-8") as f:
            f.write("x")
    for rel, name in (("logs", "run.log"), ("catalog", "catalog.db"), ("state/backup", "keep.bin")):
        prepare(rel, name)
    loop = _braced_block(UNINSTALL, "$dirs = @(")
    script = ("$Root = " + _ps_string(d) + "\n"
              "$KeepState = $false\n"
              "$dirsRemoved = @()\n"
              "$backupSkip = @('logs')\n"
              "$backupKept = $false\n"
              "$dataCopyOk = $true\n"
              + loop + "\n"
              + "'LOGS=' + (Test-Path -LiteralPath (Join-Path $Root 'logs'))\n"
              + "'CATALOG=' + (Test-Path -LiteralPath (Join-Path $Root 'catalog'))\n"
              + "'REMOVED=' + ($dirsRemoved -join ',')\n")
    out = _run_ps(script)
    def val(key):
        got = [ln[len(key) + 1:] for ln in out.splitlines() if ln.startswith(key + "=")]
        assert len(got) == 1, "цикл удаления не отработал: " + out[-800:]
        return got[0]
    assert val("LOGS") == "True", "каталог с неудачной копией удалён: " + out[-800:]
    assert val("CATALOG") == "False", "обычный каталог не удалён при пропуске соседа: " + out[-800:]
    assert "logs" in val("REMOVED"), "оставленный каталог не попал в проверку чистоты: " + out[-800:]


def test_backup_directory_is_never_removed():
    # Решение архитектора 30.12.2026: снятие не удаляет в state\backup ничего и
    # никогда. Иначе второе снятие тихо уничтожает копию первого — тот же путь
    # потери данных, против которого писалась находка.
    t = text()
    skip_at = t.index("if ($rel -eq 'state\\backup') {")
    delete_at = t.index("Remove-Item $p -Recurse -Force -ErrorAction Stop")
    assert skip_at < delete_at, "пропуск каталога копий идёт до удаления"
    block = t[skip_at:delete_at]
    assert "continue" in block
    assert "Get-ChildItem" not in block, "содержимое каталога копий разбирать нельзя"
    assert "$backupKept = $true" in block
    assert "каталог state\\backup сохранён целиком" in t


def test_report_names_the_copy():
    t = text()
    assert "Write-Host ('backup=' + $(if ($backupRoot) { $backupRoot } else { '' }))" in t
    assert "Write-Host ('backup_files=' + $backupFiles)" in t
    assert "Write-Host ('backup_bytes=' + $backupBytes)" in t
    assert "копия данных оставлена намеренно" in t


def test_keep_state_skips_the_copy():
    # При -KeepState ничего не удаляется, значит и копия не нужна.
    t = text()
    block = t[t.index("# 1b."):t.index("# 2. Каталоги")]
    assert block.count("if (-not $KeepState) {") == 1


def test_pplx_svc_stays_intentionally_without_force_accounts():
    """Решение 30.12.2026: без -ForceAccounts остаток pplx_svc намеренный.

    Раньше пропуск шёл в problems, поэтому прогон без ключа давал код 2 по
    построению, а документ окна требует код 0. Теперь остаток объявляется
    отдельной строкой вывода и код 0 достижим; с ключом поведение прежнее.
    """
    t = text()
    assert "$accountsIntentional += $n" in t
    assert "оставлено намеренно (pplx_svc, для удаления -ForceAccounts)" in t
    assert "учётки оставлены без -ForceAccounts" not in t
    assert "if (($n -eq 'pplx_svc') -and (-not $ForceAccounts))" in t


def test_profiles_of_service_accounts_are_removed_without_force_accounts():
    """Задача 1.5.29: профили perpl_eng и perpl_svc снимаются вместе с учётками.

    До правки Remove-PerplUserProfile вызывался только под -ForceAccounts:
    учётки удалялись, профили оставались за удалённым SID и попадали в
    проверку чистоты, то есть код 2 был гарантирован на любой машине.
    Дефект D9: профиль ищется по SID из ProfileList, поэтому вызов передаёт
    SID службы, а не собирает путь из имени учётки.
    """
    t = text()
    assert "if ($ForceAccounts) { Remove-PerplUserProfile -Name $n }" not in t
    assert "\n            Remove-PerplUserProfile -Name $n -Sid $svcSid\n" in t


def test_profile_check_skips_pplx_svc_without_force_accounts():
    """Код 0 достижим без -ForceAccounts при живом профиле pplx_svc.

    Снятие оставляет профиль pplx_svc намеренно, поэтому проверка чистоты
    обязана пропускать его без ключа: иначе намеренный остаток снова даёт
    код 2 по построению.
    """
    t = text()
    block = t[t.index("$profilesLeft = @()"):t.index("if ($profilesLeft.Count -gt 0)")]
    assert "foreach ($n in @((Get-PerplAccountSecretMap).Keys)) {" in block
    assert "@('perpl_eng', 'perpl_svc', 'pplx_svc')" not in t, "своего списка учёток снятие не держит"
    assert "if (($n -eq 'pplx_svc') -and (-not $ForceAccounts)) { continue }" in block
    assert "if (-not [string]::IsNullOrWhiteSpace($profPath)) { $profilesLeft += $n }" in block


def test_ngrok_authtoken_machine_variable_survives_removal():
    """Машинная переменная владельца переживает снятие.

    Стирание ломало повторную установку: модулю 11 неоткуда взять токен, а
    DEEPSEEK_API_KEY и MCP_BEARER снятие не трогало — асимметрия.
    """
    t = text()
    assert "SetEnvironmentVariable('NGROK_AUTHTOKEN', $null" not in t
    assert "Машинная переменная NGROK_AUTHTOKEN не стирается" in t


def test_perpl_tasks_are_removed_and_checked():
    """Задача PerplInitdb переживала снятие и оставалась с паролем удалённой учётки.

    Блокер 2 P4E (31.12.2026): снимается ровно имя PerplInitdb, маска 'Perpl*'
    не годится — она снимала задачи окна и резерв владельца, то есть страховку
    канала в момент его снятия. Поэтому проверка утверждает точный список и
    отсутствие маски.
    """
    t = text()
    assert "$installerTasks = @('PerplInitdb')" in t
    assert "Get-ScheduledTask -TaskName 'Perpl*'" not in t
    assert "Unregister-ScheduledTask -TaskName $t.TaskName -Confirm:$false" in t
    assert "$tasksLeft" in t
    assert "('задачи остались: '" in t


def test_defender_exclusion_leftover_is_visible():
    """Remove-MpPreference глушится, поэтому остаток исключения проверяется чтением."""
    t = text()
    assert "Get-MpPreference -ErrorAction Stop" in t
    assert "исключение Defender осталось: " in t


def test_frozen_value_carriers_are_reported():
    """Политика канала и бинарь ngrok переживают снятие — это должно звучать в выводе."""
    t = text()
    assert "замороженные носители значений переживают снятие" in t
    assert "config\\ngrok-policy.yml" in t


def test_backup_copy_is_described_as_dpapi_of_install_account():
    t = text()
    assert "копия содержит DPAPI-блобы учётной записи установки" in t


def test_batch_logon_right_is_removed_with_the_service_account():
    """Право SeBatchLogonRight снимается вместе с учёткой perpl_svc.

    Установщик выдаёт право для разового задания пробы ключа в приёмке 8.2; без
    снятия политика узла оставила бы SID удалённой учётки. Способ тот же, что в
    установщике, и решение принимает контрольная выгрузка, а не код возврата
    secedit: он бывает 1 и при успехе.
    """
    t = text()
    assert "function Remove-PerplBatchLogonRight {" in t
    helper = t.split("function Remove-PerplBatchLogonRight {", 1)[1].split("if (-not $KeepAccounts) {", 1)[0]
    # Своего цикла снятие не держит: оно зовёт общий помощник правки политики в режиме
    # снятия, а само решение принимает контрольная выгрузка внутри помощника.
    assert "Invoke-PerplUserRightPolicy -Right 'SeBatchLogonRight' -Sid $Sid -Mode remove" in helper
    assert "/export /cfg" not in helper, "у снятия снова свой цикл выгрузки политики"
    common = COMMON.read_text(encoding="utf-8-sig")
    assert "function Invoke-PerplUserRightPolicy {" in common, "нет общего цикла правки политики"
    cycle = common.split("function Invoke-PerplUserRightPolicy {", 1)[1].split("\nfunction ", 1)[0]
    assert "/export /cfg" in cycle
    assert "/configure /db" in cycle
    assert "/areas USER_RIGHTS" in cycle
    assert "if ($Mode -eq 'remove' -and -not $present) { return @{ result = 'absent'; entries = $entries.Count } }" in cycle, \
        "отсутствие SID — пропуск, а не ошибка"
    assert "не снято: контрольная выгрузка его содержит" in cycle


def test_batch_logon_right_configure_runs_silently_and_never_asks_to_overwrite():
    """Рецепт secedit при снятии права тот же, что в установщике: /quiet без /overwrite.

    Красное окно 31.12.2026 дал /overwrite: secedit спрашивает подтверждение
    перезаписи базы, ответа в неинтерактивном задании нет, код 3, право не
    применяется. В снятии вызов был написан так же; тест пинит рецепт по всем
    вызовам /configure в файле.
    """
    # Свой вызов применения политики у снятия не завёлся: цикл один на пакет и живёт в
    # common.psm1, поэтому рецепт /quiet без /overwrite пинится по общему циклу.
    t = text()
    assert "/configure /db" not in t, "у снятия снова свой вызов secedit /configure"
    common = COMMON.read_text(encoding="utf-8-sig")
    cycle = common.split("function Invoke-PerplUserRightPolicy {", 1)[1].split("\nfunction ", 1)[0]
    calls = [
        line for line in cycle.splitlines()
        if "Invoke-PerplProcess" in line and "/configure /db" in line
    ]
    assert calls, "в общем цикле нет вызова secedit /configure: право не снимется"
    for line in calls:
        assert "/areas USER_RIGHTS /quiet" in line, (
            "вызов secedit /configure без /quiet ждёт ответа в неинтерактивном запуске: " + line.strip()
        )
        assert "/overwrite" not in line, (
            "secedit /configure с /overwrite спрашивает подтверждение перезаписи базы: " + line.strip()
        )


def test_batch_logon_right_removal_runs_before_the_account_is_deleted():
    t = text()
    assert "$svcSid = [string](Get-LocalUser -Name $n).SID.Value" in t, "SID берётся у учётки, не по имени"
    assert t.index("$null = Remove-PerplBatchLogonRight -Sid $svcSid") < t.index("Remove-LocalUser -Name $n")


def test_unsuccessful_right_removal_is_reported_as_a_remainder():
    t = text()
    assert "$policyLeft += $n" in t
    assert "право SeBatchLogonRight не снято: " in t


def test_batch_logon_right_is_removed_for_every_removed_account():
    """Право SeBatchLogonRight снимается у каждой удаляемой учётки, не только perpl_svc.

    Установщик выдаёт право двум учёткам: perpl_svc шагом accounts для разового
    задания пробы ключа и pplx_svc шагом AgentSecrets для разовой задачи initdb.
    Привязка снятия к имени perpl_svc оставляла право pplx_svc на узле при
    -ForceAccounts, а политика держала висячий SID удалённой учётки.
    """
    t = text()
    block = t[t.index("foreach ($n in @((Get-PerplAccountSecretMap).Keys)) {"):t.index("Remove-LocalUser -Name $n")]
    assert "$null = Remove-PerplBatchLogonRight -Sid $svcSid" in block
    assert "if ($n -eq 'perpl_svc') {" not in block, (
        "снятие batch-права снова привязано к имени учётки: право pplx_svc останется"
    )


def test_account_list_comes_from_the_shared_map_and_is_complete_there():
    """Перечень учёток один — в common.psm1; снятие своего списка не держит.

    Свой список в снятии расходился с картой установщика: правка карты не доходила
    до снятия, и учётка, добавленная в установку, оставалась на узле.
    """
    t = text()
    assert "@('perpl_eng', 'perpl_svc', 'pplx_svc')" not in t, "в снятии снова свой список учёток"
    assert "Get-PerplAccountSecretMap" in t, "снятие берёт перечень из общей карты"
    common = COMMON.read_text(encoding="utf-8-sig")
    start = common.index("function Get-PerplAccountSecretMap {")
    block = common[start:common.index("\n}\n", start)]
    for name, secret in (
        ("perpl_eng", "PERPL_ENG_PASSWORD"),
        ("perpl_svc", "PERPL_SVC_PASSWORD"),
        ("pplx_svc", "PPLX_SVC_PASSWORD"),
    ):
        assert "'" + name + "'" in block, "карта не называет учётку " + name
        assert "'" + secret + "'" in block, "карта не называет секрет учётки " + name


def test_profile_leftover_is_resolved_by_sid_not_by_a_folder_name():
    """Проверка чистоты ищет профиль по SID в ProfileList, а не по C:\\Users\\<имя>.

    Повторная установка даёт суффиксную папку профиля (pplx_svc.FOK-AI по
    прецеденту perpl_probe.FOK-AI), поэтому проверка по имени отвечала «чисто»
    при живом профиле, то есть давала ложную зелень.
    """
    t = text()
    block = t[t.index("$profilesLeft = @()"):t.index("if ($profilesLeft.Count -gt 0)")]
    assert "$checkSid = [string]$svcSidByName[$n]" in block
    assert "$profPath = Get-PerplProfilePath -Sid $checkSid" in block
    assert "Join-Path 'C:\\Users'" not in block, "проверка чистоты снова собирает путь из имени"


def test_sid_of_a_removed_account_survives_until_the_cleanliness_check():
    """SID снятой учётки запоминается до Remove-LocalUser: после него имени нет."""
    t = text()
    assert "$svcSidByName = @{}" in t
    assert "$svcSidByName[$n] = $svcSid" in t
    assert t.index("$svcSidByName[$n] = $svcSid") < t.index("Remove-LocalUser -Name $n")


def test_profile_list_record_without_a_folder_is_a_remainder():
    """Запись ProfileList без каталога — остаток: вход учётки получил бы старый профиль."""
    t = text()
    block = t[t.index("$profilesLeft = @()"):t.index("if ($profilesLeft.Count -gt 0)")]
    assert "if (-not [string]::IsNullOrWhiteSpace($profPath)) { $profilesLeft += $n }" in block
    assert "Test-Path $prof" not in block, "проверка снова смотрит только на каталог, а не на запись"


def test_unknown_sid_is_a_warning_not_a_silent_green():
    """Неизвестный SID не даёт молчаливой зелени: проверка ProfileList названа несделанной."""
    t = text()
    assert "SID неизвестен, запись ProfileList не проверена" in t


def _readlines_loops(source: str) -> list:
    """Тела циклов foreach по [System.IO.File]::ReadLines.

    Ранний выход из такого цикла в Windows PowerShell 5.1 не освобождает файл:
    перечислитель строк не закрывается, и файл остаётся занятым до сборки мусора.
    """
    bodies = []
    for match in re.finditer(r"foreach\s*\([^)]*ReadLines\(", source):
        start = source.index("{", match.end())
        depth = 0
        for index in range(start, len(source)):
            if source[index] == "{":
                depth += 1
            elif source[index] == "}":
                depth -= 1
                if depth == 0:
                    bodies.append(source[start:index + 1])
                    break
    return bodies


def test_journal_read_does_not_hold_the_file_open():
    """Журнал установки читается целиком: ранний выход держал state\\install занятым.

    Снятие на FOK падало на удалении state\\install с сообщением «файл используется
    другим процессом» и возвращало 2: цикл по ReadLines выходил по break, а в
    Windows PowerShell 5.1 такой выход не закрывает перечислитель строк.
    """
    sources = {
        "uninstall-fok.ps1": text(),
        "common.psm1": COMMON.read_text(encoding="utf-8-sig"),
    }
    for name, source in sources.items():
        for body in _readlines_loops(source):
            assert not re.search(r"\b(break|return)\b", body), (
                name + ": ранний выход из цикла по ReadLines оставляет файл открытым")
    assert "[System.IO.File]::ReadAllLines($journal)" in sources["uninstall-fok.ps1"], (
        "журнал снятия читается целиком до разбора")


def _journal_run(pg_left: str, incomplete: str, skip=(), exit_code: str = "") -> dict:
    # Живой прогон блоков 1в и 1г, цикла удаления и раздела 6 на временном
    # корне: что осталось на диске после снятия при заданных признаках и коде
    # возврата. Код по умолчанию выводится из признаков: живая база и сорванная
    # копия ставят его сами, любой другой код 2 приходит от служб, учёток и
    # проверки чистоты (D95).
    import os
    import tempfile
    d = tempfile.mkdtemp()
    for rel in ("state/install", "state/secrets", "state/pgsql-data"):
        path = os.path.join(d, *rel.split("/"))
        os.makedirs(path, exist_ok=True)
        with open(os.path.join(path, "f.bin"), "w", encoding="utf-8") as f:
            f.write("x")
    t = text()
    keep = t[t.index("# 1в."):t.index("# 2. Каталоги")]
    loop = _braced_block(UNINSTALL, "$dirs = @(")
    journal = t[t.index("# 6. Журнал"):t.index("Write-Host ('Откат завершён'")]
    if not exit_code:
        exit_code = "2" if (pg_left == "$true" or incomplete == "$true") else "0"
    skip_ps = "@(" + ", ".join(_ps_string(s) for s in skip) + ")"
    script = ("$Root = " + _ps_string(d) + "\n"
              "$KeepState = $false\n"
              "$dirsRemoved = @()\n"
              "$backupSkip = " + skip_ps + "\n"
              "$backupKept = $false\n"
              "$dataCopyOk = $true\n"
              "$exitCode = " + exit_code + "\n"
              "$pgLeft = " + pg_left + "\n"
              "$incompleteCopy = " + incomplete + "\n"
              + keep + "\n"
              + loop + "\n"
              + journal + "\n"
              + "'INSTALL=' + (Test-Path -LiteralPath (Join-Path $Root 'state\\install'))\n"
              + "'SECRETS=' + (Test-Path -LiteralPath (Join-Path $Root 'state\\secrets'))\n"
              + "'PGDATA=' + (Test-Path -LiteralPath (Join-Path $Root 'state\\pgsql-data'))\n")
    out = _run_ps(script)
    got = {}
    for key in ("INSTALL", "SECRETS", "PGDATA"):
        vals = [ln[len(key) + 1:] for ln in out.splitlines() if ln.startswith(key + "=")]
        assert len(vals) == 1, "блок 1г не отработал: " + out[-800:]
        got[key] = vals[0]
    return got


def test_the_journal_survives_a_live_database():
    # D91: без журнала повторное снятие отказывает, поэтому при незакрытой базе
    # каталог state\install остаётся. Секреты при живой базе тоже остаются:
    # база ими пользуется, и удалять их нельзя.
    got = _journal_run("$true", "$false")
    assert got["INSTALL"] == "True", "журнал удалён при незакрытой базе: " + str(got)
    assert got["SECRETS"] == "True", "секреты удалены при незакрытой базе: " + str(got)
    assert got["PGDATA"] == "True", "каталог базы удалён при незакрытой базе: " + str(got)


def test_the_journal_survives_a_failed_copy():
    # D91: неудачная копия уже оставляет источники, и журнал остаётся по той же
    # причине — иначе повторить снятие нечем.
    got = _journal_run("$false", "$true", skip=("state\\secrets", "state\\pgsql-data"))
    assert got["INSTALL"] == "True", "журнал удалён при сорванной копии: " + str(got)
    assert got["SECRETS"] == "True", "источник секретов удалён при сорванной копии: " + str(got)
    assert got["PGDATA"] == "True", "источник базы удалён при сорванной копии: " + str(got)


def test_the_journal_survives_any_code_two():
    # D95: код 2 ставится не только живой базой и сорванной копией, но и
    # службами, учётками и самой проверкой чистоты, а они становятся известны
    # уже после удаления каталогов. Журнал обязан остаться при любом коде 2,
    # иначе повторное снятие отказывает «журнал установки не найден» и остатки
    # убираются только вручную.
    got = _journal_run("$false", "$false", exit_code="2")
    assert got["INSTALL"] == "True", (
        "журнал удалён при коде 2 без живой базы и без сорванной копии: " + str(got))
    assert got["SECRETS"] == "False", "секреты остались без причины: " + str(got)
    assert got["PGDATA"] == "False", "каталог базы остался без причины: " + str(got)


def test_a_clean_removal_still_deletes_the_journal():
    # Обратная сторона D91: полное снятие убирает журнал как раньше, иначе
    # каталог установки перестал бы сниматься вовсе.
    got = _journal_run("$false", "$false")
    assert got["INSTALL"] == "False", "при полном снятии журнал обязан уйти: " + str(got)
    assert got["SECRETS"] == "False", "при полном снятии секреты обязаны уйти: " + str(got)
    assert got["PGDATA"] == "False", "при полном снятии база обязана уйти: " + str(got)


def test_the_copy_failure_is_recorded_as_an_incomplete_removal():
    # Признак неполного снятия ставится в обработчике отказа копии и даёт код 2,
    # а по коду возврата в разделе 6 решается судьба журнала (D95).
    t = text()
    assert "$incompleteCopy = $false" in t, "признак неполного снятия не объявлен"
    assert t.index("$incompleteCopy = $false") < t.index("$backupRel = 'state\\backup\\uninstall-'"), \
        "признак объявлен после копии"
    catch_at = t.index("$backupSkip = $present")
    assert t.index("$incompleteCopy = $true") > catch_at, "признак не ставится при отказе копии"
    assert t.index("$incompleteCopy = $true") < t.index("# 1г."), "признак ставится после решения о журнале"


def test_the_journal_is_decided_after_the_cleanliness_check():
    # D95: решение о журнале принимается в разделе 6, после проверки чистоты и
    # после цикла удаления, иначе код 2 от служб, учёток и проверки чистоты
    # приходил бы уже без журнала. Шаг 2 каталог state\install не трогает.
    t = text()
    assert "if ($rel -eq 'state\\install') {" in t, "шаг 2 снова удаляет журнал"
    section = t.index("# 6. Журнал")
    assert section > t.index("$dirs = @("), "решение о журнале стоит до цикла удаления"
    assert section > t.index("if ($problems.Count -gt 0) { $exitCode = 2 }"), \
        "решение о журнале стоит до проверки чистоты"


def test_the_report_names_the_kept_journal_and_secrets():
    t = text()
    assert "каталог state\\install оставлен намеренно: журнал нужен повторному снятию" in t
    assert "каталог state\\secrets оставлен на месте: база не остановлена, секреты ей нужны" in t


INSTALL = ROOT / "installer" / "fok" / "install-fok.ps1"
SAID = "каталог state\\install оставлен намеренно: журнал нужен повторному снятию"


def _install_text() -> str:
    return INSTALL.read_text(encoding="utf-8-sig")


def _run_ps_rc(script: str):
    """Живой прогон с кодом возврата: блоки снятия выходят через exit."""
    import subprocess
    import tempfile
    pwsh = _pwsh_path()
    if pwsh is None:
        import pytest
        pytest.skip("pwsh не найден: поведение снятия живьём не проверяется")
    with tempfile.TemporaryDirectory() as td:
        path = pathlib.Path(td) / "proof.ps1"
        path.write_text(script, encoding="utf-8")
        out = subprocess.run([pwsh, "-NoProfile", "-NonInteractive", "-File", str(path)],
                             capture_output=True, text=True, timeout=180)
    return (out.stdout or "") + (out.stderr or ""), out.returncode


def _section6_run(rename_lock: str = "", late_lock: str = "", return_fails: bool = False) -> dict:
    # Живой прогон раздела 6 и итоговой строки о журнале на временном корне
    # (D97). Занятость задаётся подменой команд: настоящая блокировка файла
    # требует Windows, а отказ — обычное исключение с текстом системы.
    # rename_lock — занятость внутри каталога или самого каталога: на Windows она
    # обнаруживается переименованием, поэтому подмена роняет Rename-Item.
    # late_lock — файл, занятый уже после переименования: подмена роняет его
    # удаление. return_fails — отказ возврата журнала из соседнего каталога.
    import os
    import tempfile
    d = tempfile.mkdtemp()
    inst = os.path.join(d, "state", "install")
    os.makedirs(inst)
    for name in ("install-journal.jsonl", "a-first.log", "z-last.log"):
        with open(os.path.join(inst, name), "w", encoding="utf-8") as f:
            f.write("JOURNAL-ONE" if name == "install-journal.jsonl" else "x")
    t = text()
    section = t[t.index("# 6. Журнал"):t.index("Write-Host ('Откат завершён'")]
    report = _braced_block(UNINSTALL, "if ($journalKept) {")
    script = ("$Root = " + _ps_string(d) + "\n"
              "$KeepState = $false\n"
              "$exitCode = 0\n"
              "$journal = Join-Path $Root 'state\\install\\install-journal.jsonl'\n")
    if rename_lock:
        script += ("function Rename-Item {\n"
                   "    [CmdletBinding()]\n"
                   "    param([Parameter(Mandatory=$true)][string]$LiteralPath, [string]$NewName)\n"
                   "    throw [System.IO.IOException]::new('файл занят другим процессом')\n"
                   "}\n")
    if late_lock:
        script += ("function Remove-Item {\n"
                   "    [CmdletBinding()]\n"
                   "    param([Parameter(Mandatory=$true)][string]$LiteralPath,"
                   " [switch]$Recurse, [switch]$Force)\n"
                   "    if ((Split-Path -Leaf $LiteralPath) -eq " + _ps_string(late_lock) + ") {\n"
                   "        throw [System.IO.IOException]::new('файл занят другим процессом')\n"
                   "    }\n"
                   "    Microsoft.PowerShell.Management\\Remove-Item -LiteralPath $LiteralPath"
                   " -Recurse:$Recurse -Force:$Force -ErrorAction Stop\n"
                   "}\n")
    if return_fails:
        script += ("function Move-Item {\n"
                   "    [CmdletBinding()]\n"
                   "    param([Parameter(Mandatory=$true)][string]$LiteralPath, [string]$Destination)\n"
                   "    throw [System.IO.IOException]::new('файл занят другим процессом')\n"
                   "}\n")
    script += (section + "\n" + report + "\n"
               + "$main = Join-Path $Root 'state\\install\\install-journal.jsonl'\n"
               + "$aside = Join-Path $Root 'state\\install~\\install-journal.jsonl'\n"
               + "'JOURNAL=' + (Test-Path -LiteralPath $main)\n"
               + "'JOURNAL_ASIDE=' + (Test-Path -LiteralPath $aside)\n"
               + "'CONTENT=' + $(if (Test-Path -LiteralPath $main) { Get-Content -LiteralPath $main -Raw }"
               + " elseif (Test-Path -LiteralPath $aside) { Get-Content -LiteralPath $aside -Raw } else { '' })\n"
               + "'INSTALL=' + (Test-Path -LiteralPath (Join-Path $Root 'state\\install'))\n"
               + "'ASIDE=' + (Test-Path -LiteralPath (Join-Path $Root 'state\\install~'))\n"
               + "'KEPT=' + $journalKept\n"
               + "'EXIT=' + $exitCode\n")
    out = _run_ps(script)
    got = {"OUT": out}
    for key in ("JOURNAL", "JOURNAL_ASIDE", "INSTALL", "ASIDE", "KEPT", "EXIT"):
        vals = [ln[len(key) + 1:] for ln in out.splitlines() if ln.startswith(key + "=")]
        assert len(vals) == 1, "раздел 6 не отработал: " + out[-800:]
        got[key] = vals[0]
    content = [ln[len("CONTENT="):] for ln in out.splitlines() if ln.startswith("CONTENT=")]
    got["CONTENT"] = content[0].strip() if content else ""
    return got


def test_a_clean_removal_deletes_the_journal_and_leaves_nothing_beside():
    # Переименование и три приёма не мешают чистому снятию: журнал уходит
    # последним, каталог тоже, соседнего каталога не остаётся, итог о
    # сохранённом журнале молчит (D97).
    got = _section6_run()
    assert got["JOURNAL"] == "False", "при полном снятии журнал обязан уйти: " + str(got)
    assert got["INSTALL"] == "False", "каталог state\\install остался: " + str(got)
    assert got["ASIDE"] == "False", "соседний каталог остался при чистом снятии: " + str(got)
    assert got["KEPT"] == "False", "признак сохранения журнала при чистом снятии: " + str(got)
    assert got["EXIT"] == "0", "чистое снятие ответило кодом: " + str(got)
    assert SAID not in got["OUT"], "итог говорит о сохранении удалённого журнала: " + got["OUT"][-800:]


def test_a_locked_journal_stops_the_removal_before_any_deletion():
    # Журнал открыт без доступа на удаление: переименование каталога на Windows
    # отказывает, до первого удаления дело не доходит, журнал остаётся на месте
    # с тем же содержимым, и итог говорит правду (D97).
    got = _section6_run(rename_lock="install-journal.jsonl")
    assert got["JOURNAL"] == "True", "журнал исчез при занятом журнале: " + str(got)
    assert got["CONTENT"] == "JOURNAL-ONE", "содержимое журнала изменилось: " + str(got)
    assert got["ASIDE"] == "False", "каталог переименован при занятом журнале: " + str(got)
    assert got["EXIT"] == "2", "отказ переименования прошёл зелёным: " + str(got)
    assert SAID in got["OUT"], "итог молчит о фактически сохранённом журнале: " + got["OUT"][-800:]


def test_a_locked_directory_stops_the_removal_before_any_deletion():
    # Сам каталог занят как текущий у процесса: на Windows отказывает то же
    # переименование, и ни один файл не удаляется (D97).
    got = _section6_run(rename_lock="state\\install")
    assert got["JOURNAL"] == "True", "журнал исчез при занятом каталоге: " + str(got)
    assert got["CONTENT"] == "JOURNAL-ONE", "содержимое журнала изменилось: " + str(got)
    assert got["ASIDE"] == "False", "каталог переименован при занятом каталоге: " + str(got)
    assert got["EXIT"] == "2", "отказ переименования прошёл зелёным: " + str(got)


def test_a_locked_neighbour_stops_the_removal_before_any_deletion():
    # Соседний файл занят: по имени до журнала или после — отказ приходит на
    # переименовании, журнал не двигается (D97).
    got = _section6_run(rename_lock="z-last.log")
    assert got["JOURNAL"] == "True", "журнал исчез при занятом соседе: " + str(got)
    assert got["CONTENT"] == "JOURNAL-ONE", "содержимое журнала изменилось: " + str(got)
    assert got["EXIT"] == "2", "отказ переименования прошёл зелёным: " + str(got)
    assert SAID in got["OUT"], "итог молчит о фактически сохранённом журнале: " + got["OUT"][-800:]


def test_a_deletion_failure_returns_the_journal_to_its_place():
    # Сбой удаления уже после переименования: журнал возвращается в state\install,
    # иначе повторное снятие откажет «журнал установки не найден» (D91, D95, D97).
    got = _section6_run(late_lock="z-last.log")
    assert got["JOURNAL"] == "True", "журнал не возвращён после сбоя удаления: " + str(got)
    assert got["CONTENT"] == "JOURNAL-ONE", "содержимое журнала изменилось: " + str(got)
    assert got["EXIT"] == "2", "сбой удаления прошёл зелёным: " + str(got)
    assert SAID in got["OUT"], "итог молчит о фактически сохранённом журнале: " + got["OUT"][-800:]
    assert "каталог state\\install~ остался с неудалённым содержимым" in got["OUT"], (
        "остаток соседнего каталога не назван: " + got["OUT"][-800:])


def test_a_failed_return_names_the_actual_path_and_stays_silent():
    # Возврат не удался: журнал остался у соседа, и итог обязан назвать
    # фактический путь, а строку о state\install не печатать (D97).
    got = _section6_run(late_lock="z-last.log", return_fails=True)
    assert got["JOURNAL"] == "False", "журнал оказался на месте вопреки отказу возврата: " + str(got)
    assert got["JOURNAL_ASIDE"] == "True", "журнал не остался у соседа: " + str(got)
    assert got["CONTENT"] == "JOURNAL-ONE", "содержимое журнала изменилось: " + str(got)
    assert got["EXIT"] == "2", "отказ возврата прошёл зелёным: " + str(got)
    assert "install~" in got["OUT"] and "файл остался по пути" in got["OUT"], (
        "фактический путь журнала не назван: " + got["OUT"][-800:])
    assert SAID not in got["OUT"], "итог говорит о каталоге, которого нет: " + got["OUT"][-800:]


def _recovery_run(main_journal: bool, aside: bool, aside_journal: bool,
                  keep_state: bool = False, aside_files=("a-first.log",),
                  main_files=()) -> dict:
    # Живой прогон восстановления в начале снятия (D97 ревизия 2): судим по
    # файлу журнала, а не по наличию каталога. С D99 прогон идёт и с -KeepState,
    # и берёт настоящую функцию разбора соседа из того же раздела 0.
    import os
    import tempfile
    d = tempfile.mkdtemp()
    inst = os.path.join(d, "state", "install")
    asidep = os.path.join(d, "state", "install~")
    os.makedirs(inst)
    if main_journal:
        with open(os.path.join(inst, "install-journal.jsonl"), "w", encoding="utf-8") as f:
            f.write("MAIN")
    for name in main_files:
        with open(os.path.join(inst, name), "w", encoding="utf-8") as f:
            f.write("занято")
    if aside:
        os.makedirs(asidep)
        for name in aside_files:
            with open(os.path.join(asidep, name), "w", encoding="utf-8") as f:
                f.write("x")
        if aside_journal:
            with open(os.path.join(asidep, "install-journal.jsonl"), "w", encoding="utf-8") as f:
                f.write("ASIDE")
    t = text()
    block = t[t.index("# 0. Остаток прерванного снятия"):
              t.index("$journal = Join-Path $JournalDir 'install-journal.jsonl'")]
    script = ("$Root = " + _ps_string(d) + "\n"
              "$JournalDir = Join-Path $Root 'state\\install'\n"
              "$KeepState = $" + ("true" if keep_state else "false") + "\n"
              + block + "\n'CONTINUED'\n")
    out, rc = _run_ps_rc(script)
    return {"OUT": out, "RC": rc, "INST": inst, "ASIDE": asidep}


def test_an_interrupted_removal_is_recovered_before_the_journal_check():
    # R1: журнал у соседа, в state\install его нет. Повтор снятия обязан вернуть
    # журнал и убрать соседа, иначе проверка журнала остановит его до раздела 6
    # и журнал останется недостижимым (D97 ревизия 2).
    import os
    got = _recovery_run(main_journal=False, aside=True, aside_journal=True)
    assert "CONTINUED" in got["OUT"], "снятие не пошло обычным путём: " + got["OUT"][-800:]
    assert got["RC"] == 0, "восстановление ответило кодом: " + str(got["RC"]) + " " + got["OUT"][-400:]
    journal = os.path.join(got["INST"], "install-journal.jsonl")
    assert os.path.exists(journal), "журнал не возвращён в state\\install"
    with open(journal, encoding="utf-8") as f:
        assert f.read() == "ASIDE", "содержимое журнала изменилось при возврате"
    assert not os.path.exists(got["ASIDE"]), "соседний каталог остался после восстановления"


def test_a_journal_in_two_places_stops_the_removal():
    # R2: журнал есть и на месте, и у соседа — выбирать нельзя, оба пути в тексте,
    # ничего не удалено (D97 ревизия 2).
    import os
    got = _recovery_run(main_journal=True, aside=True, aside_journal=True)
    assert got["RC"] == 2, "два журнала не остановили снятие: " + str(got["RC"])
    assert "CONTINUED" not in got["OUT"], "снятие пошло дальше при двух журналах"
    assert "найден в двух местах" in got["OUT"], "оба пути не названы: " + got["OUT"][-800:]
    assert os.path.exists(os.path.join(got["INST"], "install-journal.jsonl")), "журнал на месте удалён"
    assert os.path.exists(os.path.join(got["ASIDE"], "install-journal.jsonl")), "журнал у соседа удалён"


def test_an_aside_without_a_journal_is_cleared_and_the_removal_goes_on():
    # R2, вторая половина: журнал на месте, у соседа его нет — сосед удаляется,
    # снятие идёт обычным путём (D97 ревизия 2).
    import os
    got = _recovery_run(main_journal=True, aside=True, aside_journal=False)
    assert got["RC"] == 0, "снятие не продолжилось: " + str(got["RC"]) + " " + got["OUT"][-400:]
    assert "CONTINUED" in got["OUT"], "снятие не пошло обычным путём"
    assert not os.path.exists(got["ASIDE"]), "соседний каталог остался"
    assert os.path.exists(os.path.join(got["INST"], "install-journal.jsonl")), "журнал на месте пропал"


def test_an_aside_without_any_journal_finishes_the_removal():
    # R3: журнала нет нигде, сосед есть — прежнее снятие дошло до удаления
    # журнала, то есть почти закончилось: сосед убирается, код 0, дальше не идём
    # (D97 ревизия 2).
    import os
    got = _recovery_run(main_journal=False, aside=True, aside_journal=False)
    assert got["RC"] == 0, "почти законченное снятие ответило кодом: " + str(got["RC"])
    assert "CONTINUED" not in got["OUT"], "снятие пошло дальше, хотя снимать нечего"
    assert not os.path.exists(got["ASIDE"]), "соседний каталог остался"
    assert not os.path.exists(got["INST"]), (
        "пустой state\\install остался после кода 0: его создаёт Initialize в начале снятия, "
        "а при коде 0 остатков быть не должно")
    assert "снимать больше нечего" in got["OUT"], "исход не назван: " + got["OUT"][-800:]


def test_with_keep_state_the_whole_aside_returns_to_the_state_directory():
    # D99: -KeepState означает «состояние не удалять», поэтому сосед не удаляется,
    # а его содержимое целиком возвращается в state\\install: журнал и всё, что
    # осталось от прерванного снятия.
    import os
    got = _recovery_run(main_journal=False, aside=True, aside_journal=True,
                        keep_state=True, aside_files=("a-first.log", "z-last.log"))
    assert got["RC"] == 0, "возврат ответил кодом: " + str(got["RC"]) + " " + got["OUT"][-400:]
    assert "CONTINUED" in got["OUT"], "снятие не пошло обычным путём: " + got["OUT"][-800:]
    journal = os.path.join(got["INST"], "install-journal.jsonl")
    assert os.path.exists(journal), "журнал не возвращён в state\\install"
    with open(journal, encoding="utf-8") as f:
        assert f.read() == "ASIDE", "содержимое журнала изменилось при возврате"
    for name in ("a-first.log", "z-last.log"):
        path = os.path.join(got["INST"], name)
        assert os.path.exists(path), "содержимое соседа не возвращено: " + name
        with open(path, encoding="utf-8") as f:
            assert f.read() == "x", "содержимое файла изменилось при возврате: " + name
    assert not os.path.exists(got["ASIDE"]), "пустой соседний каталог остался"


def test_with_keep_state_an_aside_without_a_journal_returns_its_content():
    # D99, вторая половина R2: журнал на месте, у соседа его нет. Сосед не
    # удаляется, его содержимое возвращается, снятие идёт обычным путём.
    import os
    got = _recovery_run(main_journal=True, aside=True, aside_journal=False, keep_state=True)
    assert got["RC"] == 0, "снятие не продолжилось: " + str(got["RC"]) + " " + got["OUT"][-400:]
    assert "CONTINUED" in got["OUT"], "снятие не пошло обычным путём"
    assert os.path.exists(os.path.join(got["INST"], "a-first.log")), (
        "содержимое соседа не возвращено в state\\install")
    with open(os.path.join(got["INST"], "install-journal.jsonl"), encoding="utf-8") as f:
        assert f.read() == "MAIN", "журнал на месте изменился"
    assert not os.path.exists(got["ASIDE"]), "пустой соседний каталог остался"


def test_with_keep_state_the_leftover_returns_instead_of_being_deleted():
    # D99, R3: журнала нет нигде, сосед есть. Без ключа остаток убирается, а под
    # -KeepState он возвращается в state\\install, и каталог состояния остаётся:
    # ключ именно это и обещает.
    import os
    got = _recovery_run(main_journal=False, aside=True, aside_journal=False, keep_state=True)
    assert got["RC"] == 0, "почти законченное снятие ответило кодом: " + str(got["RC"])
    assert "CONTINUED" not in got["OUT"], "снятие пошло дальше, хотя снимать нечего"
    assert os.path.exists(os.path.join(got["INST"], "a-first.log")), (
        "остаток не возвращён в state\\install под -KeepState")
    assert os.path.exists(got["INST"]), "state\\install удалён, хотя -KeepState его сохраняет"
    assert not os.path.exists(got["ASIDE"]), "пустой соседний каталог остался"
    assert "возвращён в state" in got["OUT"], "исход не назван: " + got["OUT"][-800:]


def test_with_keep_state_the_journal_returns_first_and_a_occupied_name_stops_the_rest():
    # D99: журнал возвращается первым, поэтому при занятом имени в state\\install
    # он уже на месте, когда возврат остального останавливается кодом 2; занятый
    # файл не перезаписан, остаток соседа цел и назван.
    import os
    got = _recovery_run(main_journal=False, aside=True, aside_journal=True,
                        keep_state=True, aside_files=("a-first.log",),
                        main_files=("a-first.log",))
    assert got["RC"] == 2, "занятое имя не остановило возврат: " + str(got["RC"]) + " " + got["OUT"][-400:]
    assert "CONTINUED" not in got["OUT"], "снятие пошло дальше при неудачном возврате"
    journal = os.path.join(got["INST"], "install-journal.jsonl")
    assert os.path.exists(journal), (
        "журнал не вернулся первым: при занятом имени он обязан быть уже на месте")
    with open(journal, encoding="utf-8") as f:
        assert f.read() == "ASIDE", "содержимое журнала изменилось при возврате"
    with open(os.path.join(got["INST"], "a-first.log"), encoding="utf-8") as f:
        assert f.read() == "занято", "занятый файл перезаписан"
    assert os.path.exists(os.path.join(got["ASIDE"], "a-first.log")), (
        "остаток соседа пропал при отказе возврата")
    assert "имя уже занято в state" in got["OUT"], "занятое имя не названо: " + got["OUT"][-800:]
    assert "путь " in got["OUT"], "путь остатка не назван: " + got["OUT"][-800:]


def _install_fn_text(name: str) -> str:
    src = _install_text()
    start = src.index("function " + name + " {")
    lines = src[start:].splitlines()
    block = [lines[0]]
    for line in lines[1:]:
        block.append(line)
        if line == "}":
            break
    return "\n".join(block)


def test_the_installer_refuses_without_writing_a_journal():
    # Остаток прерванного снятия останавливает установку, и отказ НЕ пишет в
    # журнал (D97, находка живой пробы): запись создавала новый
    # install-journal.jsonl рядом с журналом у соседа, следующее снятие отвечало
    # «журнал найден в двух местах», и оператор, выполнивший совет установщика,
    # застревал навсегда. Здесь исполняется настоящая функция отказа и настоящий
    # блок проверки из файла; подмена журнала пишет файл так же, как боевая, —
    # поэтому запись видна как появившийся файл, а не как мнение теста.
    import os
    import tempfile
    src = _install_text()
    start = src.index("$asideLeft = Join-Path $Root 'state\\install~'")
    lines = src[start:].splitlines()
    block = [lines[0]]
    for line in lines[1:]:
        block.append(line)
        if line == "}":
            break
    assert block[1].startswith("if (Test-Path -LiteralPath $asideLeft)"), block[:2]
    results = {}
    for has_aside in (True, False):
        d = tempfile.mkdtemp()
        os.makedirs(os.path.join(d, "state", "install"))
        if has_aside:
            os.makedirs(os.path.join(d, "state", "install~"))
        stub = ("function Write-PerplJournal {\n"
                "    param($Event, $Step, $Data)\n"
                "    Add-Content -LiteralPath (Join-Path $JournalDir 'install-journal.jsonl') "
                "-Value ('JOURNAL ' + $Event + ' ' + $Step)\n"
                "}\n")
        script = ("$Root = " + _ps_string(d) + "\n"
                  "$JournalDir = Join-Path $Root 'state\\install'\n"
                  + stub
                  + _install_fn_text("Fail-BeforeStart") + "\n"
                  "try {\n"
                  + "\n".join(block) + "\n"
                  "'CONTINUED'\n"
                  "} catch { 'CAUGHT: ' + $_.Exception.Message }\n"
                  "'CODE=' + $script:PerplFailCode\n"
                  "'JOURNAL=' + (Test-Path -LiteralPath (Join-Path $JournalDir 'install-journal.jsonl'))\n")
        results[has_aside] = _run_ps_rc(script)
    out, rc = results[True]
    assert rc == 0, "разбор отказа не дошёл до конца: " + str(rc) + " " + out[-400:]
    assert "CAUGHT: обнаружено незавершённое снятие, сначала завершите uninstall" in out, (
        "отказ не назван: " + out[-800:])
    assert "CODE=2" in out, "отказ не помечен кодом 2: " + out[-400:]
    assert "JOURNAL=False" in out, (
        "отказ записал в журнал и создал новый install-journal.jsonl: " + out[-800:])
    assert "CONTINUED" not in out, "установка пошла дальше при остатке снятия"
    out2, rc2 = results[False]
    assert rc2 == 0 and "CONTINUED" in out2, "установка отказала без остатка снятия: " + out2[-400:]
    assert "JOURNAL=False" in out2, "журнал появился без остатка снятия: " + out2[-400:]


def test_the_journal_is_deleted_after_everything_else():
    # Порядок в исходнике: каталог сначала переименовывается, журнал удаляется
    # отдельным вызовом после остального содержимого, и рекурсивного удаления
    # каталога целиком больше нет — именно оно уносило журнал по пути (D97).
    t = text()
    assert "Remove-Item -LiteralPath $installState -Recurse" not in t, (
        "рекурсивное удаление каталога целиком вернулось")
    rename_at = t.index("Rename-Item -LiteralPath $installState -NewName 'install~'")
    loop_at = t.index("foreach ($child in @(Get-ChildItem -LiteralPath $workState -Force))")
    journal_at = t.index("Remove-Item -LiteralPath $journalInWork -Force -ErrorAction Stop")
    assert rename_at < loop_at < journal_at, "порядок переименования, удаления и журнала нарушен"
    assert t.index("$journalKept = Test-Path -LiteralPath $journal") > journal_at, (
        "признак сохранения журнала ставится не по файлу на диске")
    assert t.index("# 0. Остаток прерванного снятия") < t.index("if (-not (Test-Path $journal)) { throw"), (
        "восстановление стоит после проверки журнала")


# D100, блокер Б1: снятие обязано писать отметки прогона. Без них снятие с
# кодом 2 оставляло журнал с зелёными шагами установки и без следа снятия, а
# следующий цикл установки пропускал шаги как уже выполненные и отвечал зелёным
# кодом 0 на пустом корне. Проверки живые: отметки берутся из самого снятия,
# журнал настоящий, решение об оборванном прогоне принимает
# Test-PerplUnfinishedRun из common.psm1 — та же функция, которой установщик
# отказывает (install-fok.ps1, раздел 2б).


def _run_markers(exit_code: str, journal_present: bool) -> dict:
    """Живой прогон отметок снятия на временном журнале.

    В журнале до снятия лежит законченный прогон установки с зелёным шагом:
    ровно то состояние, в котором установщик пропускал шаги. Дальше идёт начало
    прогона снятия из исходника, затем раздел 6а при заданном коде возврата.
    Отсутствие журнала к концу чистого снятия — это исход раздела 6, когда
    каталог state\\install удалён вместе с журналом.
    """
    import os
    import tempfile
    d = tempfile.mkdtemp()
    jdir = os.path.join(d, "state", "install")
    os.makedirs(jdir, exist_ok=True)
    t = text()
    starts = [ln for ln in t.splitlines()
              if ln.strip() == "Write-PerplJournal -Event run_start -Step 'uninstall-fok'"]
    assert len(starts) == 1, "начало прогона снятия не найдено ровно один раз: " + str(len(starts))
    end_block = _braced_block(UNINSTALL, "if ($exitCode -eq 0 -and (Test-Path -LiteralPath $journal)) {")
    journal = os.path.join(jdir, "install-journal.jsonl")
    delete_after = ""
    if not journal_present:
        delete_after = "Remove-Item -LiteralPath $journal -Force\n"
    script = ("Import-Module " + _ps_string(str(COMMON)) + " -Force\n"
              "$Root = " + _ps_string(d) + "\n"
              "Initialize-PerplInstaller -Root $Root -JournalDir " + _ps_string(jdir) + "\n"
              "Write-PerplJournal -Event run_start -Step 'install-fok'\n"
              "Write-PerplJournal -Event ok -Step 'prefect'\n"
              "Write-PerplJournal -Event run_end -Step 'install-fok'\n"
              "$journal = Join-Path " + _ps_string(jdir) + " 'install-journal.jsonl'\n"
              "$exitCode = " + exit_code + "\n"
              "Write-PerplJournal -Event run_start -Step 'uninstall-fok'\n"
              + delete_after
              + end_block + "\n"
              "Write-Output ('U=' + [string](Test-PerplUnfinishedRun))\n"
              "Write-Output ('J=' + [string](Test-Path -LiteralPath $journal))\n"
              "$lines = @()\n"
              "if (Test-Path -LiteralPath $journal) { $lines = [System.IO.File]::ReadAllLines($journal) }\n"
              "Write-Output ('N=' + [string]($lines.Count))\n")
    out = _run_ps(script)
    got = {}
    for key in ("U", "J", "N"):
        vals = [ln[len(key) + 1:] for ln in out.splitlines() if ln.startswith(key + "=")]
        assert len(vals) == 1, "прогон отметок не отработал: " + out[-800:]
        got[key] = vals[0]
    return got


def test_a_code_two_removal_leaves_the_run_unfinished():
    # Блокер Б1: при коде 2 отметки конца нет, значит прогон снятия незакончен,
    # и установка поверх него отказывает, а не отвечает зелёным на пустом корне.
    got = _run_markers("2", True)
    assert got["U"] == "True", "снятие с кодом 2 оставило законченный прогон: " + str(got)
    assert got["J"] == "True", "журнал пропал при коде 2: " + str(got)


def test_a_clean_removal_closes_the_run_while_the_journal_stays():
    # Обратная сторона: при коде 0 с -KeepState журнал остаётся, и прогон обязан
    # быть закрыт, иначе следующая установка приняла бы законченное снятие за
    # оборванное и отказала бы без причины.
    got = _run_markers("0", True)
    assert got["U"] == "False", "чистое снятие оставило прогон незаконченным: " + str(got)
    assert got["J"] == "True", "журнал пропал до раздела 6: " + str(got)
    assert got["N"] == "5", "отметки снятия не дописались в тот же журнал: " + str(got)


def test_a_clean_removal_does_not_recreate_the_deleted_journal():
    # Чистое снятие без -KeepState убирает журнал вместе с state\install: писать
    # некуда, и файл заново не создаётся.
    got = _run_markers("0", False)
    assert got["J"] == "False", "снятие создало журнал заново: " + str(got)
    assert got["U"] == "False", "обрыв найден без журнала: " + str(got)


def test_the_run_start_precedes_every_deletion():
    # Начало прогона обязано стоять до первого удаления: иначе обрыв снятия
    # между удалением и отметкой снова оставил бы журнал без следа снятия.
    t = text()
    start_at = t.index("Write-PerplJournal -Event run_start -Step 'uninstall-fok'")
    assert start_at > t.index("if (-not (Test-Path $journal)) { throw"), (
        "начало прогона стоит до проверки журнала: писать было бы некуда")
    assert start_at < t.index("# 1. Службы стека окна 8.1"), "начало прогона стоит после служб"
    assert start_at < t.index("$services = @("), "начало прогона стоит после удаления служб"
    assert start_at < t.index("$dirs = @("), "начало прогона стоит после удаления каталогов"


def test_the_run_end_is_decided_by_the_return_code_after_the_journal_fate():
    # Конец прогона ставится по итоговому коду и после решения о судьбе журнала:
    # иначе код 2, полученный в разделе 6, закрывал бы прогон как чистый.
    t = text()
    end_at = t.index("if ($exitCode -eq 0 -and (Test-Path -LiteralPath $journal)) {")
    assert end_at > t.index("# 6. Журнал"), "конец прогона ставится до решения о журнале"
    assert end_at > t.index("$journalKept = Test-Path -LiteralPath $journal"), (
        "конец прогона ставится до конца раздела 6")
    block = _braced_block(UNINSTALL, "if ($exitCode -eq 0 -and (Test-Path -LiteralPath $journal)) {")
    assert "Write-PerplJournal -Event run_end -Step 'uninstall-fok'" in block, (
        "отметка конца прогона пропала")


# D100, пункт 2 «тупик копии»: отсутствие источников данных — не неудача копии.
# Признак «копия не сделана» запрещал удаление state\backups и держал код 2
# навсегда, хотя копировать было нечего. Проверка живая: блок копии и цикл
# удаления берутся из исходника и прогоняются на временном корне.


def _nothing_to_copy_run(pg_left: str = "$false") -> dict:
    import os
    import tempfile
    d = tempfile.mkdtemp()
    dumps = os.path.join(d, "state", "backups")
    os.makedirs(dumps, exist_ok=True)
    with open(os.path.join(dumps, "dump.bin"), "w", encoding="utf-8") as f:
        f.write("x")
    t = text()
    copy = t[t.index("# 1b."):t.index("# 2. Каталоги")]
    loop = _braced_block(UNINSTALL, "$dirs = @(")
    script = ("$Root = " + _ps_string(d) + "\n"
              "$KeepState = $false\n"
              "$pgLeft = " + pg_left + "\n"
              "$dirsRemoved = @()\n"
              "$backupKept = $false\n"
              "$exitCode = 0\n"
              + copy + "\n"
              + loop + "\n"
              "Write-Output ('COPYOK=' + [string]$dataCopyOk)\n"
              "Write-Output ('INCOMPLETE=' + [string]$incompleteCopy)\n"
              "Write-Output ('EXIT=' + [string]$exitCode)\n"
              "Write-Output ('DUMPS=' + [string](Test-Path -LiteralPath (Join-Path $Root 'state\\backups')))\n")
    out = _run_ps(script)
    got = {}
    for key in ("COPYOK", "INCOMPLETE", "EXIT", "DUMPS"):
        vals = [ln[len(key) + 1:] for ln in out.splitlines() if ln.startswith(key + "=")]
        assert len(vals) == 1, "прогон копии не отработал: " + out[-800:]
        got[key] = vals[0]
    return got


def test_no_sources_mean_nothing_to_copy_not_a_failed_copy():
    # Копировать нечего — значит копия не сорвана: иначе state\backups остаётся
    # на диске, попадает в проверку чистоты, и снятие отвечает кодом 2 навсегда.
    got = _nothing_to_copy_run()
    assert got["COPYOK"] == "True", "отсутствие источников сочтено сорванной копией: " + str(got)
    assert got["DUMPS"] == "False", "прежние дампы остались при пустых источниках: " + str(got)
    assert got["INCOMPLETE"] == "False", "снятие помечено неполным без причины: " + str(got)
    assert got["EXIT"] == "0", "снятие ответило кодом без остатка: " + str(got)


def test_a_live_database_keeps_the_dumps_even_without_sources():
    # Живая база остаётся отдельным запретом (D90): под записью копия недоказуема,
    # поэтому прежние дампы не удаляются, даже если секретов на диске уже нет.
    got = _nothing_to_copy_run("$true")
    assert got["COPYOK"] == "False", "живая база перестала запрещать удаление дампов: " + str(got)
    assert got["DUMPS"] == "True", "дампы удалены при живой базе: " + str(got)


# D100, дополнение аудитора: снятие обязано само находить остатки разовых
# заданий CLI хранилища. Их ставит шаг 88/89 под именем perpl-vault-cli-<метка>,
# в описании задания лежит значение ключа, а убийство процесса оставляет задание
# жить: finally не выполняется. Ищем по точному префиксу, а не по широкой маске —
# иначе унесли бы задания окна и резерв владельца. Проверка живая: блок 4а
# берётся из исходника, а планировщик подменён списком задач.


def _tasks_removal_run() -> dict:
    import tempfile
    d = tempfile.mkdtemp()
    t = text()
    block = t[t.index("# 4а."):t.index("# 5. Проверка")]
    script = (
        "$script:Tasks = @('PerplInitdb', 'perpl-vault-cli-abc123', 'perpl-window-install', 'perpl-tunnel-mgmt-temp')\n"
        "$script:Removed = @()\n"
        "function Get-ScheduledTask {\n"
        "    param([string]$TaskName)\n"
        "    $all = @($script:Tasks | ForEach-Object { [pscustomobject]@{ TaskName = $_ } })\n"
        "    if ($TaskName) { return @($all | Where-Object { $_.TaskName -eq $TaskName }) }\n"
        "    return $all\n"
        "}\n"
        "function Unregister-ScheduledTask {\n"
        "    param([string]$TaskName, [switch]$Confirm)\n"
        "    $script:Removed += $TaskName\n"
        "    $script:Tasks = @($script:Tasks | Where-Object { $_ -ne $TaskName })\n"
        "}\n"
        "$tasksRemoved = @()\n"
        "$Root = " + _ps_string(d) + "\n"
        + block + "\n"
        "Write-Output ('REMOVED=' + ($script:Removed -join ','))\n"
        "Write-Output ('LEFT=' + ($script:Tasks -join ','))\n"
        "Write-Output ('LISTED=' + ($tasksRemoved -join ','))\n")
    out = _run_ps(script)
    got = {}
    for key in ("REMOVED", "LEFT", "LISTED"):
        vals = [ln[len(key) + 1:] for ln in out.splitlines() if ln.startswith(key + "=")]
        assert len(vals) == 1, "прогон задач не отработал: " + out[-800:]
        got[key] = vals[0]
    return got


def test_leftover_vault_cli_tasks_are_found_and_removed():
    got = _tasks_removal_run()
    removed = got["REMOVED"].split(",")
    assert "perpl-vault-cli-abc123" in removed, "остаток задания CLI не снят: " + str(got)
    assert "PerplInitdb" in removed, "задание initdb не снято: " + str(got)
    assert "perpl-vault-cli-abc123" in got["LISTED"].split(","), (
        "снятое задание не попало в отчёт: " + str(got))


def test_window_tasks_and_owner_reserve_survive_the_removal():
    # Широкая маска 'perpl-*' унесла бы страховку канала и задания окна: снятие
    # обязано трогать только свои имена.
    got = _tasks_removal_run()
    left = got["LEFT"].split(",")
    assert "perpl-window-install" in left, "снято задание окна: " + str(got)
    assert "perpl-tunnel-mgmt-temp" in left, "снят резерв владельца: " + str(got)


def test_the_leftover_search_uses_the_exact_prefix_and_the_same_check_list():
    # Поиск идёт по точному префиксу имени, и найденное входит в тот же список,
    # которым пользуется проверка чистоты: иначе остаток не попал бы ни в снятие,
    # ни в отчёт.
    t = text()
    assert "$vaultCliPrefix = 'perpl-vault-cli-'" in t, "префикс заданий CLI не назван"
    assert "StartsWith($vaultCliPrefix" in t, "поиск идёт не по точному префиксу"
    search_at = t.index("$vaultCliPrefix = 'perpl-vault-cli-'")
    loop_at = t.index("foreach ($tn in $installerTasks) {", search_at)
    unregister_at = t.index("Unregister-ScheduledTask -TaskName $t.TaskName", search_at)
    assert search_at < loop_at < unregister_at, "поиск заданий стоит после удаления"
    assert "$installerTasks += $taskName" in t, "найденное имя не входит в список снятия"
    check_at = t.index("foreach ($tn in $installerTasks) {", unregister_at)
    assert check_at > unregister_at, "проверка чистоты не видит найденные задания"
    assert "-like 'perpl-*'" not in t, "широкая маска вернулась в снятие"
