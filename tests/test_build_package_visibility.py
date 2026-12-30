"""Состав пакета FOK не зависит от платформы сборки.

П36, решение архитектора 30.12.2026 по живому блокеру: сборка пакета на Linux
положила в пакет 567 файлов исходников API хранилища вместо 574 и не сказала об
этом. Причина — перечисление состава через Get-ChildItem без -Force: в PowerShell
для Linux файлы с точкой в начале имени скрытые и в перечисление не попадают, в
Windows они не скрытые. Скрытыми оказались .dockerignore, .env.example,
.gitignore и .vercelignore, то есть пакет уехал бы с другим составом и с другим
происхождением в bundle.lock.json.

Проверяется:

1. Оба источника состава пакета перечисляются через инвариант, а не голым
   Get-ChildItem: расхождение обязано останавливать сборку.
2. Инвариант сравнивает перечисление с -Force и без и называет имена файлов,
   из-за которых состав разошёлся.
3. Лок несёт все три числа состава: перечислено, отгружено, исключено. По двум
   числам нельзя отличить платформенную потерю файлов от намеренного исключения.

Живые прогоны: скрытый файл в каталоге обязан давать отказ с его именем, чистый
каталог обязан проходить. Скрытость задаётся по платформе: на Linux точкой в
начале имени, на Windows атрибутом Hidden, потому что точка там ничего не скрывает.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BUILDER = ROOT / "tools" / "build-fok-package.ps1"
FUNCTION = "function Get-PackageCompositionFiles {"


def builder_text() -> str:
    return BUILDER.read_text(encoding="utf-8-sig")


def _pwsh():
    found = shutil.which("pwsh")
    if found:
        return found
    fallback = Path("/tmp/pwsh/pwsh")
    if fallback.exists():
        return str(fallback)
    return None


def function_source() -> str:
    text = builder_text()
    start = text.index(FUNCTION)
    end = text.index("\n}\n", start) + 3
    return text[start:end]


def run_probe(tmp_path: Path, body: str):
    script = tmp_path / "probe.ps1"
    script.write_text(function_source() + "\n" + body, encoding="utf-8-sig", newline="\n")
    pwsh = _pwsh()
    if not pwsh:
        pytest.skip("pwsh не найден: живой прогон невозможен")
    done = subprocess.run(
        [pwsh, "-NoProfile", "-File", str(script)],
        capture_output=True,
        text=True,
        timeout=180,
    )
    return done.returncode, done.stdout + done.stderr


def test_both_sources_are_enumerated_through_the_invariant() -> None:
    text = builder_text()
    assert "Get-PackageCompositionFiles -Path $AsServerSrc -Recurse" in text, (
        "состав исходников API хранилища перечисляется через инвариант"
    )
    assert "Get-PackageCompositionFiles -Path $VaultBin" in text, (
        "состав бинарников хранилища перечисляется через инвариант"
    )
    assert "@(Get-ChildItem $AsServerSrc -Recurse -File)" not in text, (
        "голое перечисление исходников без -Force теряет скрытые файлы на Linux"
    )
    assert "@(Get-ChildItem $VaultBin -File" not in text, (
        "голое перечисление бинарников без -Force теряет скрытые файлы на Linux"
    )


def test_invariant_compares_with_and_without_force() -> None:
    body = function_source()
    forced = "-File -Force -Recurse:$Recurse"
    plain = "-File -Recurse:$Recurse"
    assert forced in body, "перечисление с -Force обязано быть"
    assert plain in body, "перечисление без -Force обязано быть для сверки"
    assert body.index(forced) < body.index(plain), (
        "сначала снимается полное перечисление, потом сверочное"
    )


def test_refusal_names_the_hidden_files() -> None:
    body = function_source()
    assert "скрытые файлы" in body, "отказ обязан называть, что нашлось"
    assert "($names -join ', ')" in body, "отказ обязан перечислять имена файлов"
    assert "Сборка остановлена" in body, "расхождение состава останавливает сборку"


def test_lock_carries_three_composition_numbers() -> None:
    text = builder_text()
    lock = text[text.index("$lock = [ordered]@{"):]
    for field in (
        "as_server_src_enumerated = $asEnumerated",
        "as_server_src_shipped = $asShipped",
        "as_server_src_excluded = $asExcluded",
    ):
        assert field in lock, f"в локе нет числа состава: {field}"
    assert "$asEnumerated = $asFiles.Count" in text, "перечислено считается по полному перечислению"
    assert "$asShipped = $asInventory.Count" in text, "отгружено считается по описи пакета"
    assert "$asExcluded = $asSkipped.Count" in text, "исключено считается по списку исключений"


def test_a_hidden_file_stops_the_build_with_its_name(tmp_path: Path) -> None:
    target = tmp_path / "tree"
    target.mkdir()
    (target / "plain.txt").write_text("x", encoding="utf-8")
    body = (
        f"$dir = '{target.as_posix()}'\n"
        "if ($IsWindows) {\n"
        "    $hn = 'hidden-attr.txt'\n"
        "    Set-Content -LiteralPath (Join-Path $dir $hn) -Value 'x'\n"
        "    $i = Get-Item -LiteralPath (Join-Path $dir $hn)\n"
        "    $i.Attributes = $i.Attributes -bor [System.IO.FileAttributes]::Hidden\n"
        "} else {\n"
        "    $hn = '.dotfile.txt'\n"
        "    Set-Content -LiteralPath (Join-Path $dir $hn) -Value 'x'\n"
        "}\n"
        "Write-Host ('скрытое имя ' + $hn)\n"
        "$r = @(Get-PackageCompositionFiles -Path $dir -Recurse)\n"
        "Write-Host ('файлов ' + $r.Count)\n"
    )
    code, out = run_probe(tmp_path, body)
    assert code != 0, f"скрытый файл обязан останавливать сборку, вывод: {out}"
    assert "перечисление состава пакета расходится" in out, (
        f"отказ обязан прийти от инварианта состава, а не от другой ошибки: {out}"
    )
    hidden = "hidden-attr.txt" if "скрытое имя hidden-attr.txt" in out else ".dotfile.txt"
    assert "скрытое имя" in out, f"проба не дошла до создания скрытого файла: {out}"
    assert hidden in out.split("расходится", 1)[1], (
        f"отказ обязан называть скрытый файл {hidden}: {out}"
    )


def test_a_clean_tree_passes_the_invariant(tmp_path: Path) -> None:
    target = tmp_path / "tree"
    (target / "sub").mkdir(parents=True)
    (target / "plain.txt").write_text("x", encoding="utf-8")
    (target / "sub" / "deep.txt").write_text("y", encoding="utf-8")
    body = (
        f"$dir = '{target.as_posix()}'\n"
        "$r = @(Get-PackageCompositionFiles -Path $dir -Recurse)\n"
        "Write-Host ('файлов ' + $r.Count)\n"
    )
    code, out = run_probe(tmp_path, body)
    assert code == 0, f"дерево без скрытых файлов обязано проходить: {out}"
    assert "файлов 2" in out, f"инвариант обязан вернуть оба файла: {out}"
