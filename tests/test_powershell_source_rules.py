"""Исходники PowerShell продукта читаются Windows PowerShell 5.1.

П38, вердикт P4E 30.12.2026 по пакету FOK. Два живых дефекта, оба невидимые для
pwsh 7 и для всех прежних ворот:

1. installer/fok/modules/09-limit.ps1: двоеточие сразу после переменной внутри
   двойных кавычек ("bridge port $upPort:") — для 5.1 это ссылка на диск,
   разбор отказывает с InvalidVariableReferenceWithDrive. Лечится фигурными
   скобками вокруг имени переменной.
2. installer/fok/modules/09-bridge.ps1: файл без BOM при не-ASCII байтах — 5.1
   читает его как ANSI и получает ошибки разбора. Правило: каждый ps1/psm1 с
   не-ASCII байтами обязан нести BOM; чисто ASCII-файлу BOM не нужен.

Проверки статические и платформо-независимые: они читают байты файлов и
разбирают двойные кавычки, ничего не исполняя. Живой разбор настоящим 5.1 идёт
отдельным шагом ворот сборки (build-fok-package.yml) по каждому ps1/psm1 из
собранного пакета; здесь сторож только за тем, чтобы этот шаг не исчез молча.
"""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "build-fok-package.yml"
BOM = b"\xef\xbb\xbf"

# Области видимости PowerShell: двоеточие после них — не дефект, а ссылка на
# область. Всё остальное вида $имя: внутри двойных кавычек 5.1 отвергает.
SCOPES = {
    "script",
    "using",
    "env",
    "global",
    "local",
    "private",
    "variable",
    "function",
    "alias",
}

VARIABLE_WITH_COLON = re.compile(r"\$([A-Za-z_][A-Za-z0-9_]*):")


def script_files():
    """ps1 и psm1 под контролем git: посторонние файлы рабочего каталога не в счёт."""
    try:
        out = subprocess.check_output(
            ["git", "ls-files", "*.ps1", "*.psm1"], cwd=ROOT, text=True
        )
    except (OSError, subprocess.CalledProcessError):
        return sorted(
            p.relative_to(ROOT).as_posix()
            for p in ROOT.rglob("*")
            if p.suffix in (".ps1", ".psm1") and ".git" not in p.parts
        )
    return [line for line in out.splitlines() if line.strip()]


def double_quoted(text: str):
    """Содержимое двойных кавычек: обычных и here-string. Одинарные не в счёт."""
    out = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "#":
            j = text.find("\n", i)
            i = n if j < 0 else j
            continue
        if text.startswith('@"', i) and (i == 0 or text[i - 1] == "\n"):
            end = text.find('\n"@', i + 2)
            if end < 0:
                break
            out.append(text[i + 2:end])
            i = end + 3
            continue
        if text.startswith("@'", i) and (i == 0 or text[i - 1] == "\n"):
            end = text.find("\n'@", i + 2)
            i = n if end < 0 else end + 3
            continue
        if ch == '"':
            i += 1
            buf = []
            while i < n:
                c = text[i]
                if c == "`":
                    buf.append(text[i:i + 2])
                    i += 2
                    continue
                if c == '"':
                    if i + 1 < n and text[i + 1] == '"':
                        buf.append('""')
                        i += 2
                        continue
                    i += 1
                    break
                buf.append(c)
                i += 1
            out.append("".join(buf))
            continue
        if ch == "'":
            i += 1
            while i < n:
                c = text[i]
                if c == "'":
                    if i + 1 < n and text[i + 1] == "'":
                        i += 2
                        continue
                    i += 1
                    break
                i += 1
            continue
        i += 1
    return out


def variable_colon_hits(text: str):
    """Все $имя: внутри двойных кавычек, кроме областей видимости."""
    found = []
    for chunk in double_quoted(text):
        for match in VARIABLE_WITH_COLON.finditer(chunk):
            if match.group(1).lower() in SCOPES:
                continue
            found.append(match.group(0))
    return found


def test_every_non_ascii_script_carries_bom():
    offenders = []
    for rel in script_files():
        raw = (ROOT / rel).read_bytes()
        body = raw[len(BOM):] if raw.startswith(BOM) else raw
        if any(byte > 127 for byte in body) and not raw.startswith(BOM):
            offenders.append(rel)
    assert not offenders, (
        "файлы с не-ASCII байтами без BOM читаются 5.1 как ANSI: " + ", ".join(offenders)
    )


def test_no_variable_followed_by_colon_in_double_quotes():
    offenders = []
    for rel in script_files():
        text = (ROOT / rel).read_text(encoding="utf-8-sig", errors="replace")
        hits = variable_colon_hits(text)
        if hits:
            offenders.append(f"{rel}: {', '.join(sorted(set(hits)))}")
    assert not offenders, (
        "двоеточие сразу после переменной в двойных кавычках отвергается 5.1: "
        + "; ".join(offenders)
    )


def test_the_scanner_catches_the_live_defect():
    hit = variable_colon_hits('throw ("bridge port $upPort: the limiter")')
    assert hit == ["$upPort:"], f"дефект 09-limit обязан ловиться, получено: {hit}"
    fixed = variable_colon_hits('throw ("bridge port ${upPort}: the limiter")')
    assert fixed == [], f"фигурные скобки лечат дефект, получено: {fixed}"


def test_known_scopes_are_not_reported():
    text = '"$env:PATH" + "$script:name" + "$using:value" + "$global:x"'
    assert variable_colon_hits(text) == [], "области видимости дефектом не считаются"


def test_single_quoted_text_is_not_checked():
    text = "'select rolname || count(*) from pg_roles' + \"$ok\""
    assert variable_colon_hits(text) == [], "одинарные кавычки 5.1 не разбирает как переменные"


def test_ci_step_text_is_pure_ascii():
    """Текст шага 5.1 только ASCII: иначе шаг падает на самом себе.

    Раннер пишет скрипт шага в файл как UTF-8 без BOM, а 5.1 читает его как
    ANSI. Первый прогон шага 30.12.2026 покраснел именно так: на русских
    строках «Unexpected token» и «The string is missing the terminator».
    Русский текст в файлах репозитория допустим (там BOM), в тексте шага — нет.
    """
    text = WORKFLOW.read_text(encoding="utf-8")
    name = "      - name: Parse every packaged script with Windows PowerShell 5.1"
    start = text.index(name)
    nxt = text.find("\n      - name:", start + len(name))
    block = text[start:] if nxt < 0 else text[start:nxt]
    bad = sorted({ch for ch in block if ord(ch) > 127})
    assert not bad, f"в тексте шага 5.1 не-ASCII символы {bad}: 5.1 прочитает их как ANSI"


def test_ci_parses_packaged_scripts_with_51():
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "Parse every packaged script with Windows PowerShell 5.1" in text, (
        "в воротах сборки нет шага разбора 5.1"
    )
    start = text.index("Parse every packaged script with Windows PowerShell 5.1")
    block = text[start:start + 2200]
    assert "shell: powershell" in block, "шаг обязан идти под 5.1, а не под pwsh"
    assert "ParseFile" in block, "разбор идёт парсером PowerShell"
    assert "Expand-Archive" in block, "разбирается содержимое собранного пакета"
    assert "$PSVersionTable.PSVersion.Major -ne 5" in block, (
        "версия проверяется, иначе шаг молча уедет на 7"
    )


# Автоматические переменные, которым PowerShell 5.1 не даёт писать: присваивание
# в начале оператора падает с VariableNotWritable на узле, а не в тестах. $HOME
# объявлена ReadOnly и AllScope, и шаг 88 из-за этого не выполнялся на 5.1, пока
# структурные проверки видели текст `$home.state` и были зелёными (D98).
# $profile, $args и $input в этот список не входят: запись в них разрешена —
# проверено исполнением, AssignmentSucceeded на 7.4.6.
RESERVED_NOT_WRITABLE = ("home", "host", "pid", "error", "pshome")
RESERVED_ASSIGNMENT = re.compile(
    r"^\s*\$(?:" + "|".join(RESERVED_NOT_WRITABLE) + r")\s*=", re.IGNORECASE
)


def reserved_assignments(text: str):
    """Присваивания зарезервированным именам в начале оператора: (строка, текст)."""
    found = []
    for number, line in enumerate(text.splitlines(), start=1):
        if line.lstrip().startswith("#"):
            continue
        if RESERVED_ASSIGNMENT.match(line):
            found.append((number, line.strip()))
    return found


def test_no_assignment_to_a_reserved_variable_in_the_installer():
    offenders = []
    for rel in script_files():
        if not rel.startswith("installer/"):
            continue
        text = (ROOT / rel).read_text(encoding="utf-8-sig", errors="replace")
        for number, line in reserved_assignments(text):
            offenders.append(f"{rel}:{number}: {line}")
    assert not offenders, (
        "присваивание зарезервированной переменной падает VariableNotWritable на PS 5.1: "
        + "; ".join(offenders)
    )


def test_the_reserved_name_scanner_catches_the_live_defect():
    live = (
        "    $home = Set-PerplVaultHomeAccess -Profile "
        "([string]$ctx.vault_profile) -Account ([string]$ctx.flow_account)\n"
    )
    assert reserved_assignments(live), "сторож пропустил живой дефект шага 88"
    assert not reserved_assignments("    $vaultHome = Set-PerplVaultHomeAccess -Profile x\n")
    assert not reserved_assignments("Join-Path $home 'AppData'\n")
    assert not reserved_assignments("    # $home = old variant, kept for history\n")
    assert reserved_assignments("$PID = 1\n"), "имена сравниваются без учёта регистра"
