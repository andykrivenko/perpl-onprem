"""Токен GitHub в загрузчике необязателен: оба пути закреплены тестом.

Решение владельца от 30.12.2026, вариант Б: репозиторий публичный, поэтому
скачивание работает анонимно, а токен нужен только чтобы не попасть в
анонимный лимит запросов GitHub API. До правки загрузчик падал с текстом
«GITHUB_TOKEN_DEV не задан в окружении», и оператор обязан был завести токен
до старта, хотя права на чтение публичного репозитория токен уже не даёт.

Здесь закреплены оба поведения сразу: без переменной заголовок Authorization
не ставится и установка идёт, с переменной заголовок ставится. Тест текстовый,
потому что проверяется структура скрипта: условная постановка заголовка и
отсутствие безусловного отказа.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BOOTSTRAP = ROOT / "installer" / "fok" / "bootstrap-fok.ps1"


class TestOptionalGithubToken:
    def text(self) -> str:
        return BOOTSTRAP.read_text(encoding="utf-8-sig")

    def header_block(self) -> str:
        t = self.text()
        start = t.index("    if ($env:GITHUB_TOKEN_DEV) {")
        return t[start:t.index("\n    }\n", start) + len("\n    }\n")]

    def test_missing_token_does_not_stop_the_loader(self):
        t = self.text()
        assert "GITHUB_TOKEN_DEV не задан в окружении" not in t, (
            "отсутствие токена больше не останавливает загрузчик"
        )
        assert "if (-not $env:GITHUB_TOKEN_DEV)" not in t, "безусловного требования токена нет"
        assert "throw" not in t[: t.index("function Get-PerplRaw")], (
            "до объявления загрузки нет отказа из-за токена"
        )

    def test_header_is_set_only_when_token_present(self):
        block = self.header_block()
        assert 'Headers.Add(\'Authorization\', "token $env:GITHUB_TOKEN_DEV")' in block, (
            "с токеном заголовок Authorization ставится"
        )
        t = self.text()
        assert t.count("Headers.Add('Authorization'") == 1, (
            "заголовок ставится ровно в одном месте, и это условный блок"
        )

    def test_without_token_request_goes_anonymous(self):
        block = self.header_block()
        assert block.index("if ($env:GITHUB_TOKEN_DEV)") < block.index("Headers.Add"), (
            "постановка заголовка находится внутри проверки наличия токена"
        )
        t = self.text()
        after = t[t.index("\n    }\n", t.index("    if ($env:GITHUB_TOKEN_DEV) {")) :]
        assert "Headers.Add('Authorization'" not in after, (
            "после условного блока заголовок нигде не добавляется"
        )

    def test_public_repository_is_named_in_the_header(self):
        t = self.text()
        assert "публичного репозитория" in t, "шапка не выдаёт репозиторий за закрытый"
        assert "закрытого репозитория" not in t
