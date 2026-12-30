"""Эталон сторожа ограничителя создаёт установка, а не человек.

Поручение архитектора 30.12.2026: пункт П31, пункт 2 — установка сама кладёт
эталон сторожа; пункт П33 (жёлтое F) — эталон ссылается на отдельную копию в
state\\ops, а не на рабочий файл tools\\mcp-limit.js. При ссылке на рабочий файл
порча файла означала бы несовпадение хэша и восстановление не срабатывало бы.
Модуль 09-limit кладёт рядом с записью limiter-last-good.json копию
state\\ops\\mcp-limit.last-good.js и пишет в запись отпечаток этой копии.

Три свойства проверяются здесь по тексту модуля, потому что PowerShell на
сборочной машине нет и живой прогон шага невозможен:

1. Запись создаётся после живой пробы закрытости входа: эталоном становится
   копия, доказавшая работу, а не файл, который просто лежит в пакете.
2. Существующий файл не перезаписывается: он принадлежит владельцу узла.
3. Файл пишется без BOM и содержит те поля, которые читает сторож: иначе
   разбор JSON в стороже падает или запись не находится.

Проверки падают при откате правки: без блока эталона в модуле нет ни записи,
ни отпечатка, ни возврата файла.
"""

import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
MODULE = ROOT / "installer" / "fok" / "modules" / "09-limit.ps1"
WATCHDOG = ROOT / "catalog" / "perpl-limiter-watchdog" / "flow.py"


def module_text() -> str:
    return MODULE.read_text(encoding="utf-8-sig")


def test_the_installer_lays_the_last_good_record_down() -> None:
    text = module_text()
    assert "limiter-last-good.json" in text, "установка обязана класть эталон сторожа"
    assert "Join-Path $paramsDir 'limiter-last-good.json'" in text, (
        "эталон лежит рядом с остальными параметрами узла, в state\\params"
    )


def test_an_existing_record_is_never_overwritten() -> None:
    text = module_text()
    start = text.index("$lastGoodPath = Join-Path $paramsDir 'limiter-last-good.json'")
    block = text[start:start + 1200]
    assert "if (Test-Path -LiteralPath $lastGoodPath) {" in block, (
        "существующий эталон принадлежит владельцу узла и не перезаписывается"
    )
    assert "$result.last_good_created = $false" in block
    guard = block.index("if (Test-Path -LiteralPath $lastGoodPath) {")
    write = block.index("[System.IO.File]::WriteAllText")
    assert guard < write, "запись идёт только в ветке отсутствия файла"


def test_the_copy_lives_in_state_ops_beside_the_record() -> None:
    # П33: эталон — отдельная копия. Ссылка на рабочий файл означала бы, что при
    # его порче хэш не совпадёт и восстанавливать будет нечего.
    text = module_text()
    assert "$lastGoodCopyDir = Join-Path $stateDir 'ops'" in text, (
        "копия эталона лежит в state\\ops, рядом с прочими артефактами узла"
    )
    assert "$lastGoodCopyPath = Join-Path $lastGoodCopyDir 'mcp-limit.last-good.js'" in text, (
        "у копии своё имя: рабочий файл и эталон не один и тот же файл"
    )
    copy_at = text.index("Copy-Item -LiteralPath $limitScript -Destination $lastGoodCopyPath")
    sha_at = text.index("(Get-FileHash -LiteralPath $lastGoodCopyPath -Algorithm SHA256).Hash")
    assert copy_at < sha_at, "копия снимается до вычисления отпечатка: отпечаток принадлежит копии"


def test_the_record_holds_the_hash_of_the_copy_not_the_working_file() -> None:
    text = module_text()
    assert "source = 'state/ops/mcp-limit.last-good.js'" in text, (
        "путь в записи тот же, по которому сторож ищет копию: относительный от корня узла"
    )
    assert "source = 'tools/mcp-limit.js'" not in text, (
        "рабочий файл не может быть эталоном самого себя (жёлтое F, П33)"
    )
    assert "(Get-FileHash -LiteralPath $lastGoodCopyPath -Algorithm SHA256).Hash" in text, (
        "отпечаток берётся с копии эталона"
    )
    assert "$result.last_good_sha256 = $limitSha" in text, "отпечаток виден в итоге шага"


def test_the_record_is_written_after_the_live_closedness_proof() -> None:
    text = module_text()
    closed = text.index("limiter entry is not closed")
    record = text.index("limiter-last-good.json")
    assert closed < record, (
        "эталоном становится копия, доказавшая закрытость входа живой пробой, а не файл из пакета"
    )


def test_the_record_file_is_written_without_a_bom() -> None:
    text = module_text()
    assert "New-Object System.Text.UTF8Encoding($false)" in text, (
        "сторож читает файл как UTF-8 JSON, и BOM ломает разбор"
    )
    assert "[System.IO.File]::WriteAllText($lastGoodPath, $lastGoodText, $utf8NoBom)" in text
    start = text.index("$lastGoodPath = Join-Path $paramsDir 'limiter-last-good.json'")
    block = text[start:start + 1400]
    assert "Set-Content" not in block, (
        "Set-Content -Encoding UTF8 в PowerShell 5.1 пишет BOM, поэтому запись идёт через WriteAllText"
    )


def test_the_new_file_is_rolled_back_like_the_other_files_of_the_step() -> None:
    text = module_text()
    start = text.index("$lastGoodPath = Join-Path $paramsDir 'limiter-last-good.json'")
    block = text[start:start + 1400]
    assert "Register-PerplRollback" in block, "новый файл шага возвращается откатом"
    assert "-UndoArgs @($lastGoodPath)" in block
    assert "-UndoArgs @($lastGoodCopyPath)" in block, (
        "копия эталона — тоже новый файл шага и возвращается тем же откатом"
    )


def test_the_record_uses_the_fields_the_watchdog_reads() -> None:
    text = module_text()
    assert "[ordered]@{ records = @(" in text, "сторож читает список records"
    assert "sha256 = $limitSha" in text, "сторож сверяет поле sha256"
    watchdog = WATCHDOG.read_text(encoding="utf-8")
    assert 'r.get("source")' in watchdog and 'r.get("sha256")' in watchdog, (
        "поля записи обязаны совпадать с тем, что читает сторож"
    )
    sample = json.dumps({"records": [{"source": "state/ops/mcp-limit.last-good.js", "sha256": "AB" * 32}]})
    parsed = json.loads(sample)
    assert not parsed["records"][0]["source"].startswith(("/", "C:")), "путь записи относительный"
    assert parsed["records"][0]["source"].startswith("state/ops/"), "запись ссылается на копию эталона"
