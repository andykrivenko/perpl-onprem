"""Секреты в тексте отказа Invoke-PerplProcess: затирание до выдачи сообщения.

Пароль учётной записи службы AgentSecretsPostgres некуда деть, кроме -P у
pg_ctl register: в руководстве PostgreSQL это единственный неинтерактивный
путь, переменной окружения для него нет. Поэтому значение остаётся в
аргументах вызова, а утечка закрывается на выходе: helper получает список
секретов и заменяет их на *** в тексте таймаута и в stderr отказа.
"""

import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
COMMON = ROOT / "installer" / "fok" / "common.psm1"
MODULE_06 = ROOT / "installer" / "fok" / "modules" / "06-agentsecrets.ps1"


def helper_block() -> str:
    text = COMMON.read_text(encoding="utf-8-sig")
    assert "function Invoke-PerplProcess {" in text
    return text.split("function Invoke-PerplProcess {", 1)[1].split("\nfunction ", 1)[0]


def test_helper_takes_secret_list():
    block = helper_block()
    assert "[string[]]$Secret" in block, "helper должен принимать список секретов"


def test_timeout_message_scrubs_secret_before_throwing():
    block = helper_block()
    timeout = block.split("if (-not $p.WaitForExit($TimeoutSec * 1000)) {", 1)[1]
    scrub_at = timeout.index("$Arguments = $Arguments.Replace($s, '***')")
    throw_at = timeout.index('throw "таймаут ${TimeoutSec}s: $FilePath $Arguments"')
    assert scrub_at < throw_at, "затирание обязано идти до выдачи сообщения таймаута"


def test_refusal_stderr_scrubs_secret_before_throwing():
    block = helper_block()
    refusal = block.split("if ($p.ExitCode -ne $ExpectedExitCode) {", 1)[1]
    scrub_at = refusal.index("$errTrim = $errTrim.Replace($s, '***')")
    throw_at = refusal.index("stderr: $($errTrim.Substring(")
    assert scrub_at < throw_at, "затирание обязано идти до выдачи текста отказа"


def test_refusal_message_carries_scrubbed_stdout_tail():
    # Красное окно 31.12.2026: secedit на вопрос подтверждения отвечает в stdout,
    # stderr пуст, и отказ модуля в журнале не нёс причины. Хвост stdout обязан
    # быть в тексте отказа, а затирание секретов — идти по обоим потокам.
    block = helper_block()
    refusal = block.split("if ($p.ExitCode -ne $ExpectedExitCode) {", 1)[1]
    assert "$outTrim = $stdout.Trim()" in refusal, "хвост stdout не снят для текста отказа"
    scrub_err = refusal.index("$errTrim = $errTrim.Replace($s, '***')")
    scrub_out = refusal.index("$outTrim = $outTrim.Replace($s, '***')")
    throw_at = refusal.index("stdout: $($outTrim.Substring(")
    assert scrub_out < throw_at, "затирание секрета в stdout обязано идти до выдачи отказа"
    assert scrub_err < throw_at, "затирание секрета в stderr обязано идти до выдачи отказа"


def test_secret_list_never_lands_in_child_environment():
    # Окружение установщика и дочернего процесса не трогаем: список секретов
    # живёт только в тексте сообщений.
    block = helper_block()
    assert "SetEnvironmentVariable" not in block
    assert re.search(r"\$psi\.EnvironmentVariables\[\[string\]\$key\] = \[string\]\$Environment\[\$key\]", block)


def test_pgctl_register_passes_password_as_secret():
    text = MODULE_06.read_text(encoding="ascii")
    call = [ln for ln in text.splitlines() if "Invoke-PerplProcess -FilePath $pgCtl -Arguments $regArgs" in ln]
    assert call, "вызов pg_ctl register не найден"
    line = call[0]
    assert "-Secret @($Password)" in line, f"пароль не передан как секрет: {line}"


def test_pgctl_keeps_documented_only_option():
    # -P остаётся: у pg_ctl register нет ни окружения, ни stdin для пароля,
    # поэтому решение фиксируется в коде вместе с причиной.
    text = MODULE_06.read_text(encoding="ascii")
    needle = "-P \"' + $Password + '\""
    assert needle in text[text.index("$regArgs"):]
    assert "pg_ctl register has no environment or stdin path" in text
