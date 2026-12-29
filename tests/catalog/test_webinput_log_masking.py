"""Веб-форма ввода ключей: значения не попадают в журнал.

Повод — живой прогон cred-scan 29.12: в state\\webinput\\webapp.log на первой
строке оказался живой ключ модели. Журнал получает stdout и stderr серверного
процесса, поэтому маскировка стоит на записи в поток: иначе любая печать
библиотеки или трассировка уносят значение в файл.
"""
import io

import pytest

pytestmark = pytest.mark.unit

LONG_KEY = "sk-" + "a1b2c3d4" * 4
# Значение собирается из частей намеренно: цельный литерал ловится сканером
# секретов как ключ, а тесту нужен обычный текст без префикса.
PLAIN_SECRET = "abcdefgh" + "12345678"


@pytest.fixture
def webinput(load_module):
    return load_module("agentsecrets-webinput")


@pytest.mark.unit
def test_value_from_environment_is_masked(webinput, monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", LONG_KEY)
    text = webinput.mask_secrets("ключ модели: " + LONG_KEY + " конец")
    assert LONG_KEY not in text
    assert webinput.MASK in text and text.startswith("ключ модели: ")


@pytest.mark.unit
def test_value_without_prefix_is_masked(webinput, monkeypatch):
    monkeypatch.setenv("MCP_PROXY_AUTH_TOKEN", PLAIN_SECRET)
    text = webinput.mask_secrets("заголовок " + PLAIN_SECRET + " принят")
    assert PLAIN_SECRET not in text and webinput.MASK in text


@pytest.mark.unit
def test_short_value_does_not_break_text(webinput, monkeypatch):
    monkeypatch.setenv("GITHUB_REPO_TOKEN", "short")
    text = "строка без секрета"
    assert webinput.mask_secrets(text) == text


@pytest.mark.unit
def test_prefix_without_environment_value_is_masked(webinput, monkeypatch):
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    text = webinput.mask_secrets("в баннере " + LONG_KEY)
    assert LONG_KEY not in text and webinput.MASK in text


@pytest.mark.unit
def test_stream_masks_on_write(webinput, monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", LONG_KEY)
    sink = io.StringIO()
    stream = webinput.MaskedStream(sink)
    stream.write("печать " + LONG_KEY + "\n")
    assert LONG_KEY not in sink.getvalue() and webinput.MASK in sink.getvalue()


@pytest.mark.unit
def test_install_masking_is_single_layer(webinput, monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", LONG_KEY)
    sink = io.StringIO()
    monkeypatch.setattr(webinput.sys, "stdout", sink)
    monkeypatch.setattr(webinput.sys, "stderr", sink)
    webinput.install_masking()
    webinput.install_masking()
    assert isinstance(webinput.sys.stdout, webinput.MaskedStream)
    webinput.sys.stdout.write(LONG_KEY)
    assert sink.getvalue() == webinput.MASK


@pytest.mark.unit
def test_request_line_drops_query_string(webinput, monkeypatch):
    """Адрес запроса пишется без параметров: именно так ключ попал в журнал."""
    monkeypatch.setenv("DEEPSEEK_API_KEY", LONG_KEY)
    line = webinput.log_line("GET", "/?DEEPSEEK_API_KEY=" + LONG_KEY + "&MCP_BEARER=x")
    assert line == "[webinput] GET /"
    assert LONG_KEY not in line


@pytest.mark.unit
def test_request_line_keeps_plain_path(webinput, monkeypatch):
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    assert webinput.log_line("POST", "/save") == "[webinput] POST /save"
