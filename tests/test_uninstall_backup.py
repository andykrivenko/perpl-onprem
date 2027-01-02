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
