"""Порядок предоконной проверки на FOK: чтение отчёта после установки и снятие заданием.

Раздел 3.6 и приложение А документа окна. FOK — тестовая копия и место
развёртывания одновременно (решение владельца 31.12.2026). Задача 1.5.29:
установка идёт только заданием perpl-window-install, снятие — только заданием
perpl-window-uninstall, а команды проверки читают результат из журнала окна и
отчёта приёмки. Прямой вызов загрузчика и прямой вызов скрипта снятия из сессии
запрещены, поэтому А.11.1 не устанавливает, а читает, и А.11.2 не снимает сама.

Метка запуска: отчёт приёмки обязан принадлежать именно этому запуску установки.
Границы запуска берутся из журнала окна — строки install: starting as и
install: bootstrap exit=<код>, между ними лежит время сборки отчёта.

На FOK шесть заданий окна уже стоят после А.9, поэтому подмена регистрации в
А.11.2 не срабатывает ни разу: она остаётся страховкой для гипотетической
true-копии, где канала WinRM нет. Порядок её шагов и есть предмет проверки:
перестановка делает шаг бессмысленным — карта до снятия пуста либо подмена
переживает прогон как след, которого окно не знает.

Проверки текстовые: они читают документ и не исполняют PowerShell.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs" / "perpl-okno-zhivogo-progona-fok.md"
SECTION_FIRST = "### А.11.1 perpl-window-precheck.ps1"
SECTION_SECOND = "### А.11.2 perpl-window-precheck-uninstall.ps1"
FENCE = "```powershell"
NAMES = (
    "perpl-window-tunnel",
    "perpl-window-move",
    "perpl-window-install",
    "perpl-window-restore",
    "perpl-window-uninstall",
    "perpl-window-account-probe",
)


def section_block(section: str) -> str:
    """Текст скрипта из раздела приложения А: единственный блок powershell раздела."""
    text = DOC.read_text(encoding="utf-8")
    assert section in text, f"в документе окна нет раздела {section}"
    start = text.index(section)
    fence = text.index(FENCE, start)
    end = text.index("```", fence + len(FENCE))
    block = text[fence + len(FENCE):end]
    assert block.strip(), f"блок {section} пуст"
    return block


def first_block() -> str:
    return section_block(SECTION_FIRST)


def second_block() -> str:
    return section_block(SECTION_SECOND)


def test_the_first_command_defines_its_own_paths() -> None:
    block = first_block()
    for line in (
        "$ErrorActionPreference = 'Stop'",
        "[ValidateSet('first', 'second')][string]$Phase = 'first'",
        "$report = Join-Path $Root 'state\\\\install\\\\fok-acceptance-8.2.json'",
        "$logPath = Join-Path $LogDir ('precheck-' + $Phase + '",
    ):
        assert block.count(line) == 1, (
            "первая команда обязана определять свои пути ровно один раз: "
            + line
            + " — при разделении скрипта определения теряются"
        )


def test_the_first_command_reads_the_report_and_never_installs() -> None:
    block = first_block()
    assert "PRECHECK PASS" in block, (
        "первая команда обязана заканчиваться строкой PRECHECK PASS: на ней стоит точка приёмки для аудитора"
    )
    assert "owner_vault_login_absent" in block, (
        "первая команда обязана называть причину единственного красного критерия"
    )
    for forbidden in (
        "Start-Process",
        "run-bootstrap.cmd",
        "Start-ScheduledTask",
        "Invoke-Loader",
        "Read-Host",
    ):
        assert forbidden not in block, (
            "установка идёт только заданием perpl-window-install: в команде чтения отчёта не должно быть "
            + forbidden
        )


def test_the_first_command_binds_the_report_to_its_own_run() -> None:
    block = first_block()
    assert "install: starting as" in block, (
        "метка запуска берётся из журнала окна: строка начала работы задания установки"
    )
    assert "install: bootstrap exit=" in block, (
        "метка запуска требует и строку кода выхода задания установки"
    )
    assert "RoundtripKind" in block and "ToLocalTime()" in block, (
        "время отчёта в UTC обязано приводиться к местному времени журнала, иначе границы запуска несравнимы"
    )
    assert "the report is not from this run" in block, (
        "отчёт чужого запуска обязан отвергаться отдельной причиной отказа"
    )


def test_the_second_command_carries_all_three_phases() -> None:
    block = second_block()
    for marker in (
        "PRECHECK MAP PASS",
        "PRECHECK REMOVAL PASS",
        "PRECHECK UNINSTALL PASS",
    ):
        assert marker in block, f"вторая команда обязана иметь свою итоговую строку: {marker}"
    assert "[ValidateSet('map', 'removal', 'verify')][string]$Phase = 'map'" in block, (
        "фазы снятия обязаны быть отдельными командами: снимок до, снятие, сверка после"
    )


def test_the_removal_goes_by_the_window_task() -> None:
    block = second_block()
    assert "Start-ScheduledTask -TaskName $UninstallTask" in block, (
        "снятие обязано идти заданием perpl-window-uninstall, а не прямым вызовом из сессии"
    )
    assert "uninstall-fok.ps1" not in block, (
        "прямого вызова скрипта снятия из сессии быть не должно: канал ремонтирует задание"
    )
    assert "uninstall: exit=" in block, (
        "код снятия читается из журнала окна: задание не возвращает код команде запуска"
    )


def test_the_map_is_taken_before_the_removal_and_compared_after_it() -> None:
    block = second_block()
    register = block.index("Register-ScheduledTask")
    map_file = block.index("Set-Content -LiteralPath $MapPath")
    map_call = block.index("$map = Get-WindowTaskMap")
    start = block.index("Start-ScheduledTask -TaskName $UninstallTask")
    compare = block.index("the removal touched the window task")
    assert register < map_call, (
        "карта до снятия снимается после регистрации подмены, а не до неё"
    )
    assert map_file < start, (
        "файл карты заданий пишется до запуска задания снятия: иначе сверять будет не с чем"
    )
    assert start < compare, (
        "сверка карты идёт после снятия, а не до него"
    )


def test_the_substitute_is_removed_only_after_the_integrity_check() -> None:
    block = second_block()
    compare = block.index("the removal touched the window task")
    unregister = block.index("Unregister-ScheduledTask")
    assert compare < unregister, (
        "подмена снимается после сверки карты: до сверки она доказательство шага"
    )


def test_the_substitute_is_only_a_stand_in_for_a_missing_task() -> None:
    block = second_block()
    guard = (
        "if (Get-ScheduledTask -TaskName $n -ErrorAction SilentlyContinue) { continue }"
    )
    assert guard in block, (
        "задание, которое уже стоит, скрипт обязан оставить как есть: подмена только для отсутствующего"
    )
    for name in NAMES:
        assert f"'{name}'" in block, f"в списке заданий окна нет имени {name}"


def test_the_substitute_uses_a_harmless_action() -> None:
    block = second_block()
    assert "-Execute 'cmd.exe' -Argument '/c exit 0'" in block, (
        "подмена обязана быть безвредной: cmd.exe /c exit 0"
    )


def test_the_journals_of_the_commands_go_to_the_window_directory() -> None:
    for block in (first_block(), second_block()):
        assert "'C:\\\\ngrok-window'" in block, (
            "журналы команд пишутся в C:\\ngrok-window: снятие удаляет state\\install, "
            "и открытый файл там блокировал бы удаление"
        )
        assert "state\\\\install\\\\precheck" not in block, (
            "журнал команды в state\\install оставил бы остаток: этот каталог снятие удаляет"
        )


def test_both_blocks_are_pure_ascii() -> None:
    for block in (first_block(), second_block()):
        bad = sorted({ch for ch in block if ord(ch) > 127})
        assert not bad, f"в текстах приложения А не-ASCII символы {bad}: сухой прогон пишет блок как ASCII"


def test_the_window_section_runs_on_fok_by_window_tasks() -> None:
    text = DOC.read_text(encoding="utf-8")
    heading = "### 3.6 Предоконная проверка на FOK: чтение отчёта после установки и снятие заданием"
    assert heading in text, (
        "раздел 3.6 обязан называть FOK, чтение отчёта и снятие заданием: отдельной копии узла нет"
    )
    for old in (
        "### 3.6 Предоконная проверка на копии одной командой",
        "### 3.6 Предоконная проверка на FOK двумя командами",
    ):
        assert old not in text, f"прежнее название раздела обязано уйти: {old}"
    start = text.index(heading)
    end = text.index("## 4. Шаг 1.", start)
    section = text[start:end]
    assert "Закрытые вопросы" in section, (
        "закрытые вопросы обязаны стоять в разделе предоконной проверки"
    )
    assert section.count("Решение владельца 31.12.2026") >= 5, (
        "решения владельца обязаны быть помечены в разделе"
    )
    assert "Решение архитектора 31.12.2026 по коду снятия" in section, (
        "число входов владельца — следствие кода снятия, и решение обязано быть помечено архитектором, "
        "а не владельцем"
    )
    for marker in (
        "PRECHECK PASS",
        "PRECHECK UNINSTALL PASS",
        "зарезервированным адресом FOK",
        "вход владельца в хранилище",
        "Start-ScheduledTask -TaskName perpl-window-install",
        "pre-install-baseline",
        "-Phase first",
        "-Phase verify",
    ):
        assert marker in section, f"в разделе 3.6 нет обязательного элемента: {marker}"


def test_the_precheck_has_no_interactive_prompt() -> None:
    text = DOC.read_text(encoding="utf-8")
    start = text.index("### 3.6 ")
    end = text.index("## 4. Шаг 1.", start)
    section = text[start:end]
    assert "Read-Host" not in section, (
        "интерактивного вопроса в проверке нет: вход владельца координирует исполнитель окна"
    )
    for block in (first_block(), second_block()):
        assert "Read-Host" not in block, (
            "скрипты проверки не спрашивают ничего и не ждут нажатия Enter"
        )


def test_the_first_command_accepts_only_the_measured_vault_causes() -> None:
    block = first_block()
    for cause in (
        "owner_vault_login_absent",
        "no active project",
        "keychain-auth daemon did not match the installed binary",
    ):
        assert cause in block, (
            "в перечне причин красного W82-11 нет замера: " + cause
        )
    assert "$vaultCauses = @(" in block, (
        "причины обязаны быть перечнем, а не одиночной проверкой: замер дал два исхода"
    )
    assert "if ($cause -eq '')" in block, (
        "причина вне перечня обязана останавливать команду, а не продолжаться"
    )
    text = DOC.read_text(encoding="utf-8")
    start = text.index(SECTION_FIRST)
    end = text.index(SECTION_SECOND, start)
    prose = text[start:end]
    assert "оба означают одно" in prose, (
        "в тексте обязано быть сказано, что оба исхода замера означают одно: вход владельца не сделан"
    )
    assert "остановка, а не продолжение" in prose, (
        "причина вне перечня и ноль красных обязаны быть остановкой по тексту"
    )
