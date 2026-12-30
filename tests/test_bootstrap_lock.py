"""Загрузчик проверяет имя файла пакета и наличие отпечатка в локе.

Имя bundle_file приходит из лока и подставляется в путь dist/, поэтому
принимается только простое имя: лок с каталогом или с '..' уводил бы загрузку
за пределы dist. Лок без sha256 останавливает установку человеческой строкой:
без отпечатка пакет нечем проверить.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BOOTSTRAP = ROOT / "installer" / "fok" / "bootstrap-fok.ps1"


class TestBundleFile:
    def text(self) -> str:
        return BOOTSTRAP.read_text(encoding="utf-8-sig")

    def block(self) -> str:
        t = self.text()
        start = t.index("    $bundleName = [string]$lock.bundle_file")
        end = t.index("$size = (Get-Item $zip).Length", start)
        return t[start:end]

    def test_name_comes_from_the_lock(self):
        assert "$bundleName = [string]$lock.bundle_file" in self.block()

    def test_only_plain_file_name_is_accepted(self):
        b = self.block()
        assert "[IO.Path]::GetFileName($bundleName)" in b, "имя сверяется с простым именем файла"
        assert "-match '\\.\\.'" in b, "переход на каталог вверх отвергается"
        assert "не простое имя файла" in b, "отказ объясняется человеку"

    def test_download_uses_the_checked_name(self):
        b = self.block()
        assert 'Get-PerplRaw -Repo $Repo -Path ("dist/" + $bundleName)' in b
        assert "$lock.bundle_file" not in b[b.index("$zip = Join-Path"):], "в путь идёт проверенное имя"

    def test_absent_sha256_stops_with_a_human_line(self):
        b = self.block()
        line = [l for l in b.splitlines() if "sha256" in l and "throw" in l]
        assert line, "лок без sha256 останавливает установку"
        assert "в локе нет sha256" in line[0]
        assert "$lock.PSObject.Properties['sha256']" in b, "поле читается, а не угадывается"
