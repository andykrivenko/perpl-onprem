"""Регистрация заданий окна А.9: имя учётной записи узла берётся из хранилища.

Живая проверка А.9 от Фок_ai 31.12.2026 дала красный: блок проверки подключения
жёстко задавал имя учётной записи литералом, а в хранилище laptop_2 лежит другое
имя. С литералом сессия отвечала AccessDenied кодом 1, с именем из хранилища тем
же портом и паролем открылась, узел ответил FOK-AI, код 0. Порт, туннель, пароль
и TrustedHosts были в порядке — дефект был только в имени.

Проверки текстовые: они читают документ, ничего не исполняют и не подключаются к
узлу. Предмет — два блока А.9 (проверка подключения и регистрация): литерала
имени в них быть не должно, имя читается из окружения до открытия сессии, пустое
имя — отказ до любых действий. Отдельно закреплено, что запуск идёт через CLI
хранилища, а сверка имени узла регистронезависима: иначе будущая правка молча
вернёт прямой exe или примет разницу регистра за дефект.

Второй предмет — чтение зарегистрированных заданий в блоке регистрации. Живой
прогон на русской Windows Server 2025 дал ложный отказ кода 1 при верной
регистрации: сверка шла по листу имени принципала, а S-1-5-18 на этой локали
называется СИСТЕМА, и лист «система» не равен «system». Поэтому закреплено, что
принципалы сверяются по SID: константа S-1-5-18 для заданий SYSTEM, SID текущего
процесса для заданий узловой учётки, фактический SID читается из XML задания с
запасным переводом через NTAccount. Отсутствие задания и чужой SID обязаны
падать.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs" / "perpl-okno-zhivogo-progona-fok.md"
SECTION = "### А.9 Команды регистрации заданий окна"
NEXT = "### А.10"
FENCE = "```powershell"
LITERAL = "'fok_ai'"


def section_text() -> str:
    text = DOC.read_text(encoding="utf-8")
    assert SECTION in text, f"в документе окна нет раздела А.9: {SECTION}"
    start = text.index(SECTION)
    end = text.index(NEXT, start)
    return text[start:end]


def blocks() -> list[str]:
    """Оба блока PowerShell раздела А.9: проверка подключения и регистрация."""
    section = section_text()
    out = []
    pos = 0
    while True:
        opening = section.find(FENCE, pos)
        if opening < 0:
            break
        close = section.index("```", opening + len(FENCE))
        out.append(section[opening + len(FENCE):close])
        pos = close + 3
    assert len(out) == 2, f"в разделе А.9 ожидались два блока PowerShell, найдено {len(out)}"
    return out


def test_the_account_name_is_not_a_literal():
    for index, block in enumerate(blocks(), start=1):
        assert LITERAL not in block, (
            f"в блоке {index} раздела А.9 остался литерал имени учётной записи "
            f"{LITERAL}: имя обязано читаться из хранилища"
        )


def test_the_name_comes_from_the_vault():
    for index, block in enumerate(blocks(), start=1):
        assert "[string]$env:PERPL_WINRM_USER_FOK" in block, (
            f"в блоке {index} раздела А.9 имя учётной записи не читается из "
            "PERPL_WINRM_USER_FOK"
        )


def test_an_empty_name_stops_the_block_before_any_session():
    for index, block in enumerate(blocks(), start=1):
        refusal = block.index("PERPL_WINRM_USER_FOK is empty")
        session = block.index("$session = New-PSSession")
        assert refusal < session, (
            f"в блоке {index} раздела А.9 пустое имя обязано быть отказом до "
            "открытия сессии, а не после"
        )


def test_the_vault_is_started_as_a_cli():
    section = section_text()
    assert "node-v22.24.0-win-x64" in section and "agentsecrets.js env --" in section, (
        "команда запуска через хранилище обязана быть CLI-вариантом: node.exe плюс "
        "agentsecrets.js env --, прямой exe на laptop_2 не стартует"
    )


def test_the_node_name_check_is_documented_as_case_insensitive():
    section = section_text()
    assert "регистр не различает" in section, (
        "в тексте А.9 обязано быть зафиксировано, что -ne для строк "
        "регистронезависим: иначе разницу регистра примут за дефект"
    )


def test_the_read_back_compares_principals_by_sid():
    registration = blocks()[1]
    for marker in (
        "$systemSid = 'S-1-5-18'",
        "[System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value",
        "[string]$t.Xml",
        "NTAccount($uid)).Translate([System.Security.Principal.SecurityIdentifier])",
        r"$uid -notmatch '^S-\d-\d+(-\d+)+$'",
        "$gotSid -ne $w.Sid",
        "is absent after registration",
        "runs as ' + $gotSid + ', expected ' + $w.Sid",
    ):
        assert marker in registration, (
            "сверка принципалов в регистрации обязана идти по SID, в блоке нет: " + marker
        )
    assert "$gotLeaf" not in registration, (
        "сверка по листу имени возвращает дефект локали: на русской Windows лист "
        "СИСТЕМА не равен system, и верная регистрация получает ложный отказ"
    )
    assert "$wantLeaf" not in registration, (
        "сравнения по листу имени в регистрации быть не должно: SID не зависит от локали"
    )
