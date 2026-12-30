"""Загрузчик читает коммит-источник пакета из bundle.lock.json.

Сборщик пишет поле source_commit, но до этой правки загрузчик его не читал, и
по установке нельзя было сказать, из какого состояния репозитория собран пакет.
Проверки держат три ветки: коммит назван — печатается, поля нет — честная
строка и установка идёт, значение мусорное — отказ до распаковки.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BOOTSTRAP = ROOT / "installer" / "fok" / "bootstrap-fok.ps1"


class TestSourceCommit:
    def text(self) -> str:
        return BOOTSTRAP.read_text(encoding="utf-8-sig")

    def block(self) -> str:
        t = self.text()
        start = t.index("$srcCommit = ''")
        end = t.index("пакет собран из коммита", start)
        return t[start:t.index('\n', end) + 1]

    def test_lock_field_is_read(self):
        b = self.block()
        assert "PSObject.Properties['source_commit']" in b, "поле читается из лока, а не угадывается"

    def test_named_commit_is_printed(self):
        assert "пакет собран из коммита" in self.block()

    def test_absent_field_is_a_note_not_a_stop(self):
        b = self.block()
        absent = b[b.index("if ([string]::IsNullOrWhiteSpace($srcCommit))"):]
        branch = absent[: absent.index("} elseif")]
        assert "лок без source_commit" in branch
        assert "throw" not in branch, "отсутствие поля не останавливает установку"

    def test_garbage_value_stops_before_unpack(self):
        b = self.block()
        assert "source_commit в локе не коммит" in b
        assert "throw" in b, "мусорное значение обязано отказать"
        t = self.text()
        assert t.index("$srcCommit = ''") < t.index("Expand-Archive"), (
            "проверка коммита стоит до распаковки пакета"
        )
        assert "Expand-Archive" in t

    def test_commit_is_read_after_sha_check(self):
        t = self.text()
        assert t.index("sha256 пакета не совпал") < t.index("$srcCommit = ''"), (
            "коммит читается только для пакета, чей отпечаток уже сошёлся"
        )

    def test_builder_writes_the_field(self):
        builder = (ROOT / "tools" / "build-fok-package.ps1").read_text(encoding="utf-8-sig")
        assert "source_commit = $sourceCommit" in builder, "поле пишет сборщик"
