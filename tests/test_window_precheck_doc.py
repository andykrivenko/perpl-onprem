"""Порядок шагов предоконной проверки на FOK: две команды А.11.1 и А.11.2.

Раздел 3.6 и приложение А документа окна. FOK — тестовая копия и место
развёртывания одновременно (решение владельца 31.12.2026), поэтому проверка идёт
на самом FOK двумя командами: А.11.1 ставит стек и требует тринадцать зелёных,
А.11.2 снимает стек и сверяет карту заданий окна. Снятие идёт второй командой,
потому что пробы окна выполняются на стоящем стеке.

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


def test_the_first_command_defines_its_own_paths_and_stamp():
    block = first_block()
    for line in (
        "$ErrorActionPreference = 'Stop'",
        "$stamp = (Get-Date).ToString('yyyyMMddHHmmss')",
        "$report = Join-Path $Root 'state\\install\\fok-acceptance-8.2.json'",
        "$stateDir = Split-Path $report",
    ):
        assert block.count(line) == 1, (
            "первая команда обязана определять свои пути и метку ровно один раз: "
            + line
            + " — при разделении скрипта определения теряются"
        )


def test_the_first_command_stops_at_the_green_acceptance():
    block = first_block()
    assert "PRECHECK PASS" in block, (
        "первая команда обязана заканчиваться строкой PRECHECK PASS: на ней стоит точка приёмки для аудитора"
    )
    assert "owner_vault_login_absent" in block, (
        "первая команда обязана называть причину единственного красного критерия"
    )
    assert "precheck: removal of the stack" not in block, (
        "снятие стека в первую команду не входит: пробы окна идут на стоящем стеке"
    )
    assert "Unregister-ScheduledTask" not in block, (
        "подмена регистрации заданий окна в первую команду не входит"
    )


def test_the_second_command_carries_the_removal_and_its_own_pass_line():
    block = second_block()
    assert "precheck: removal of the stack" in block, (
        "снятие стека обязано быть во второй команде"
    )
    assert "PRECHECK UNINSTALL PASS" in block, (
        "вторая команда обязана иметь свою итоговую строку: целость заданий доказывается отдельно"
    )


def test_the_substitute_is_registered_before_the_removal():
    block = second_block()
    register = block.index("Register-ScheduledTask")
    removal = block.index("precheck: removal of the stack")
    assert register < removal, (
        "подмена заданий окна обязана регистрироваться до снятия стека, иначе карта до снятия пуста"
    )


def test_the_map_is_taken_over_the_substitute():
    block = second_block()
    register = block.index("Register-ScheduledTask")
    map_call = block.index("$tasksBefore = Get-WindowTaskMap")
    assert register < map_call, (
        "карта до снятия снимается после регистрации подмены, а не до неё"
    )


def test_the_substitute_is_removed_only_after_the_integrity_check():
    block = second_block()
    compare = block.index("the removal touched the window task")
    unregister = block.index("Unregister-ScheduledTask")
    assert compare < unregister, (
        "подмена снимается после сверки карты: до сверки она доказательство шага"
    )


def test_the_substitute_is_only_a_stand_in_for_a_missing_task():
    block = second_block()
    guard = (
        "if (Get-ScheduledTask -TaskName $n -ErrorAction SilentlyContinue) { continue }"
    )
    assert guard in block, (
        "задание, которое уже стоит, скрипт обязан оставить как есть: подмена только для отсутствующего"
    )
    for name in NAMES:
        assert f"'{name}'" in block, f"в списке заданий окна нет имени {name}"


def test_the_substitute_uses_a_harmless_action():
    block = second_block()
    assert "-Execute 'cmd.exe' -Argument '/c exit 0'" in block, (
        "подмена обязана быть безвредной: cmd.exe /c exit 0"
    )


def test_both_blocks_are_pure_ascii():
    for block in (first_block(), second_block()):
        bad = sorted({ch for ch in block if ord(ch) > 127})
        assert not bad, f"в текстах приложения А не-ASCII символы {bad}: сухой прогон пишет блок как ASCII"


def test_the_window_section_runs_on_fok_in_two_commands():
    text = DOC.read_text(encoding="utf-8")
    assert "### 3.6 Предоконная проверка на FOK двумя командами" in text, (
        "раздел 3.6 обязан называть FOK и две команды: отдельной копии узла нет"
    )
    assert "### 3.6 Предоконная проверка на копии одной командой" not in text, (
        "прежнее название раздела про копию узла и одну команду обязано уйти"
    )
    start = text.index("### 3.6 Предоконная проверка на FOK двумя командами")
    end = text.index("## 4. Шаг 1.", start)
    section = text[start:end]
    assert "Закрытые вопросы" in section, (
        "закрытые вопросы владельца обязаны стоять в разделе предоконной проверки"
    )
    assert section.lower().count("решение владельца 31.12.2026") >= 6, (
        "каждое из шести решений владельца обязано быть помечено в разделе"
    )
    for marker in (
        "PRECHECK PASS",
        "PRECHECK UNINSTALL PASS",
        "зарезервированным адресом FOK",
        "вход владельца в хранилище",
    ):
        assert marker in section, f"в разделе 3.6 нет обязательного элемента: {marker}"
