"""Копия данных перед снятием стека: без неё удаление не выполняется.

Находка аудита, раздел 12.1 пункт 2: снятие стирало state\\secrets и
state\\pgsql-data без резервной копии. Здесь проверяется порядок «копия, потом
удаление», полнота копии, права на неё и то, что при неудаче копии источник
остаётся на диске и попадает в проверку чистоты.
"""

import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
UNINSTALL = ROOT / "installer" / "fok" / "uninstall-fok.ps1"


def text() -> str:
    return UNINSTALL.read_text(encoding="utf-8-sig")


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
    assert "& icacls $backupRoot /inheritance:r /grant:r '*S-1-5-18:(F)' '*S-1-5-32-544:(F)'" in t
    assert "icacls копии данных вернул" in t


def test_source_is_not_deleted_when_the_copy_failed():
    t = text()
    assert "$backupSkip = $present" in t
    guard_at = t.index("if ($backupSkip -contains $rel) {")
    delete_at = t.index("Remove-Item $p -Recurse -Force -ErrorAction Stop")
    assert guard_at < delete_at, "проверка копии идёт до удаления каталога"
    skip_block = t[guard_at:t.index("continue", guard_at)]
    assert "$dirsRemoved += $rel" in skip_block, "оставленный каталог обязан попасть в проверку чистоты"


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
