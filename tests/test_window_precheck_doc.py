"""Порядок шагов предоконной проверки А.11: подмена заданий окна на копии.

Раздел 3.6 и приложение А.11 документа окна. На копии узла шести заданий окна
нет: их регистрирует А.9 с laptop_2 по каналу WinRM, которого на копии нет.
Поэтому скрипт проверки заводит те же шесть имён сам, снимает по ним карту до
снятия стека, сверяет карту после снятия и только после сверки снимает свою
подмену. Порядок этих шагов и есть предмет проверки: перестановка делает шаг
бессмысленным — карта до снятия пуста либо подмена переживает прогон и остаётся
на копии как след, которого окно на FOK не знает.

Проверки текстовые: они читают документ и не исполняют PowerShell.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs" / "perpl-okno-zhivogo-progona-fok.md"
SECTION = "### А.11 perpl-window-precheck.ps1"
FENCE = "```powershell"
NAMES = (
    "perpl-window-tunnel",
    "perpl-window-move",
    "perpl-window-install",
    "perpl-window-restore",
    "perpl-window-uninstall",
    "perpl-window-account-probe",
)


def precheck_block() -> str:
    """Текст скрипта из приложения А.11: единственный блок powershell раздела."""
    text = DOC.read_text(encoding="utf-8")
    assert SECTION in text, f"в документе окна нет раздела А.11: {SECTION}"
    start = text.index(SECTION)
    fence = text.index(FENCE, start)
    end = text.index("```", fence + len(FENCE))
    block = text[fence + len(FENCE):end]
    assert block.strip(), "блок А.11 пуст"
    return block


def test_the_substitute_is_registered_before_the_removal():
    block = precheck_block()
    register = block.index("Register-ScheduledTask")
    removal = block.index("precheck: removal of the stack")
    assert register < removal, (
        "подмена заданий окна обязана регистрироваться до снятия стека, иначе карта до снятия пуста"
    )


def test_the_map_is_taken_over_the_substitute():
    block = precheck_block()
    register = block.index("Register-ScheduledTask")
    map_call = block.index("$tasksBefore = Get-WindowTaskMap")
    assert register < map_call, (
        "карта до снятия снимается после регистрации подмены, а не до неё"
    )


def test_the_substitute_is_removed_only_after_the_integrity_check():
    block = precheck_block()
    compare = block.index("the removal touched the window task")
    unregister = block.index("Unregister-ScheduledTask")
    assert compare < unregister, (
        "подмена снимается после сверки карты: до сверки она доказательство шага"
    )


def test_the_substitute_is_only_a_stand_in_for_a_missing_task():
    block = precheck_block()
    guard = (
        "if (Get-ScheduledTask -TaskName $n -ErrorAction SilentlyContinue) { continue }"
    )
    assert guard in block, (
        "задание, которое уже стоит, скрипт обязан оставить как есть: подмена только для отсутствующего"
    )
    for name in NAMES:
        assert f"'{name}'" in block, f"в списке заданий окна нет имени {name}"


def test_the_substitute_uses_a_harmless_action():
    block = precheck_block()
    assert "-Execute 'cmd.exe' -Argument '/c exit 0'" in block, (
        "подмена обязана быть безвредной: cmd.exe /c exit 0"
    )


def test_the_block_is_pure_ascii():
    block = precheck_block()
    bad = sorted({ch for ch in block if ord(ch) > 127})
    assert not bad, f"в тексте А.11 не-ASCII символы {bad}: сухой прогон пишет блок как ASCII"
