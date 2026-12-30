"""Зарезервированный адрес туннеля: единый источник истины — конфигурация.

Решение владельца от 30.12.2026: адрес зарезервированного TCP-туннеля ngrok
берётся из конфигурации установки (поле tunnel.tcp_remote_addr), а не задаётся
руками на узле. Поле задано — шаг 11 кладёт адрес в окружение службы, а обёртка
передаёт его агенту как --url tcp://<адрес>. Поле пустое или отсутствует —
именованный отказ точки подготовки (provisioning fault) и в шаге 11, и в обёртке:
прежнее поведение со случайным адресом означало потерю удалённого управления
площадкой после каждого перезапуска службы (блокер E, П32).

Флаг --url, а не --remote-addr: в справке ngrok агента раздел ngrok tcp
помечает --remote-addr устаревшим и указывает --url. Это отклонение от буквы
решения зафиксировано в отчёте архитектору.

Оба пути обёртки закреплены живым прогоном: подставной агент записывает свои
аргументы, тест сверяет командную строку. Форма host:port проверяется шагом 11,
потому что собственный проверщик схемы установщика знает только ограниченный
набор ключевых слов и слово pattern отвергает как неизвестное.
"""

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT / "config" / "schema.json"
VALIDATOR = ROOT / "installer" / "fok" / "config-validate.ps1"
TUNNEL_MODULE = ROOT / "installer" / "fok" / "modules" / "11-tunnel.ps1"
WRAPPER = ROOT / "tools" / "start-ngrok-fok.ps1"
EXAMPLE = ROOT / "config" / "example.json"


def _pwsh():
    found = shutil.which("pwsh")
    if found:
        return found
    fallback = Path("/tmp/pwsh/pwsh")
    if fallback.exists():
        return str(fallback)
    return None


def _schema_keywords():
    text = VALIDATOR.read_text(encoding="utf-8-sig")
    start = text.index("$script:PerplConfigKeywords = @(")
    block = text[start:text.index(")", start)]
    return set(re.findall(r"'([^']+)'", block))


def _module_text():
    return TUNNEL_MODULE.read_text(encoding="utf-8-sig")


def _wrapper_text():
    return WRAPPER.read_text(encoding="utf-8-sig")


class TestSchemaDeclaresReservedAddress:
    """Поле объявлено в схеме и не ломает собственный проверщик установщика."""

    def test_field_is_optional_string(self):
        import json

        schema = json.loads(SCHEMA.read_text(encoding="utf-8-sig"))
        props = schema["properties"]
        assert "tunnel" in props, "схема обязана объявлять объект tunnel"
        tunnel = props["tunnel"]
        assert tunnel["type"] == "object"
        assert "tcp_remote_addr" in tunnel["properties"], "поля адреса в схеме нет"
        assert tunnel["properties"]["tcp_remote_addr"]["type"] == "string"
        assert "tcp_remote_addr" not in tunnel.get("required", []), (
            "адрес необязателен: без него туннель работает как раньше"
        )
        assert "tunnel" not in schema.get("required", []), (
            "объект tunnel необязателен целиком"
        )

    def test_declared_keywords_are_supported_by_installer_validator(self):
        import json

        schema = json.loads(SCHEMA.read_text(encoding="utf-8-sig"))
        supported = _schema_keywords()
        assert "pattern" not in supported, "проверщик не знает слово pattern"

        used = set()

        def walk(node):
            # Ключи внутри properties и required — это имена полей, а не слова схемы.
            if isinstance(node, dict):
                for key, value in node.items():
                    if key in ("properties", "required"):
                        if key == "properties":
                            for child in value.values():
                                walk(child)
                        continue
                    used.add(key)
                    walk(value)
            elif isinstance(node, list):
                for value in node:
                    walk(value)

        walk(schema["properties"]["tunnel"])
        unknown = used - supported
        assert not unknown, (
            "схема tunnel использует слова, которых проверщик не знает: "
            f"{sorted(unknown)}"
        )

    def test_sample_config_carries_no_live_address(self):
        # Пункт П8b, решение архитектора 30.12.2026: живой адрес площадки уходит
        # из публичного репозитория. Образец конфигурации остаётся с пустым полем,
        # а адрес доставляется конфигурацией узла при развёртывании — так же, как
        # это описывает окно живого прогона.
        example = json.loads(EXAMPLE.read_text(encoding="utf-8-sig"))
        tunnel = example.get("tunnel") or {}
        assert "tcp_remote_addr" in tunnel, "поле адреса из образца пропало"
        assert str(tunnel.get("tcp_remote_addr") or "") == "", (
            "в публичном образце не должно быть живого адреса"
        )
        note = str(tunnel.get("_comment") or "")
        assert "конфигурацией узла" in note, (
            "рядом с пустым полем обязан стоять комментарий о доставке адреса"
        )

    def test_address_delivery_path_is_described(self):
        # Путь доставки значения: публичный шаблон пуст, происхождение адреса
        # названо в описании поля схемы, а читает поле шаг 11. Проверка держит
        # связь «пустой шаблон — доставка конфигурацией узла», чтобы адрес не
        # вернулся в шаблон молча.
        schema = json.loads(SCHEMA.read_text(encoding="utf-8-sig"))
        desc = str(schema["properties"]["tunnel"]["properties"]["tcp_remote_addr"]["description"])
        assert "site configuration" in desc, desc
        module = TUNNEL_MODULE.read_text(encoding="utf-8-sig")
        assert "$cfg.tunnel.tcp_remote_addr" in module, "шаг 11 обязан читать поле адреса"


class TestTunnelStepPublishesAddress:
    """Шаг 11 передаёт адрес в окружение службы только когда поле задано."""

    def test_token_call_is_kept_verbatim(self):
        t = _module_text()
        literal = (
            "$null = Set-PerplNssmEnvironment -NssmPath $nssm -ServiceName "
            "'perpl-ngrok-fok' -Variables @{ NGROK_AUTHTOKEN = $ngrokToken }"
        )
        assert literal in t, "запись токена в окружение службы обязана остаться прежней"

    def test_address_call_is_guarded_by_field_and_format(self):
        t = _module_text()
        assert "$cfg.PSObject.Properties['tunnel']" in t, "шаг обязан проверять наличие поля"
        assert "$cfg.tunnel.PSObject.Properties['tcp_remote_addr']" in t
        field_at = t.index("$cfg.tunnel.PSObject.Properties['tcp_remote_addr']")
        check_at = t.index("if ($remoteAddr -notmatch ")
        call_at = t.index("@{ NGROK_TCP_REMOTE_ADDR = $remoteAddr }")
        assert field_at < check_at < call_at, (
            "адрес сперва читается, потом проверяется формат, и только затем пишется в окружение"
        )
        assert t.count("NGROK_TCP_REMOTE_ADDR") == 1, "запись адреса в окружение ровно одна"
        assert "'^[A-Za-z0-9][A-Za-z0-9.-]*:[0-9]{1,5}$'" in t, (
            "форма host:port проверяется выражением, а не доверием к входу"
        )

    def test_empty_field_stops_the_step_as_a_provisioning_fault(self):
        t = _module_text()
        start = t.index("if ([string]::IsNullOrWhiteSpace($remoteAddr)) {")
        block = t[start:t.index("\n    }\n", start)]
        assert "throw" in block, "пустой адрес обязан остановить шаг, а не оставить случайный"
        assert "provisioning fault" in block, "отказ обязан быть назван точкой подготовки"
        assert "tunnel.tcp_remote_addr" in block, "сообщение обязано называть поле конфигурации"
        assert "bootstrap-fok.ps1 -ConfigPath" in block, "сообщение обязано называть путь доставки"
        fallback = t.index("& $ngrok") if "& $ngrok" in t else None
        assert fallback is None, "в модуле нет запуска без адреса"

    def test_wrong_form_stops_the_step_with_explanation(self):
        t = _module_text()
        start = t.index("if ($remoteAddr -notmatch ")
        block = t[start:t.index("\n    }\n", start)]
        assert "throw" in block, "неверный формат адреса обязан остановить шаг"
        assert "host:port" in block, "сообщение обязано называть ожидаемую форму"
        assert "1.tcp.eu.ngrok.io:14332" in block, "сообщение обязано давать пример"

    def test_port_outside_range_stops_the_step(self):
        """Порт проверяется по диапазону 1-65535, а не только по числу цифр.

        Находка P4E 30.12.2026 (П34): шаблон host:port допускает пять цифр и
        пропускал порт 99999, а такой адрес уходит агенту туннеля, где канал
        заведомо не поднимается.
        """
        t = _module_text()
        fmt_at = t.index("if ($remoteAddr -notmatch ")
        parse_at = t.index("if ($remoteAddr -match ':(\\d{1,5})$')")
        range_at = t.index("if ($remotePort -lt 1 -or $remotePort -gt 65535)")
        write_at = t.index("@{ NGROK_TCP_REMOTE_ADDR = $remoteAddr }")
        assert fmt_at < parse_at < range_at < write_at, (
            "сперва форма адреса, затем порт из него, затем диапазон, и только потом запись в окружение службы"
        )
        block = t[range_at:t.index("\n    }\n", range_at)]
        assert "throw" in block, "порт вне диапазона обязан остановить шаг"
        assert "1-65535" in block, "сообщение обязано называть допустимый диапазон"
        assert "tunnel.tcp_remote_addr" in block, "сообщение обязано называть поле конфигурации"

    def test_port_range_is_enforced_by_the_module_itself(self):
        """Живой прогон проверки порта: текст модуля исполняется pwsh как есть."""
        pwsh = _pwsh()
        if pwsh is None:
            pytest.skip("pwsh недоступен: проверка диапазона порта не исполняется")
        t = _module_text()
        start = t.index("    if ($remoteAddr -notmatch ")
        end = t.index(
            "    $null = Set-PerplNssmEnvironment -NssmPath $nssm -ServiceName 'perpl-ngrok-fok'", start
        )
        block = t[start:end].rstrip("\n")
        script = (
            "$ErrorActionPreference='Stop'\n"
            "function CheckAddress([string]$remoteAddr) {\n"
            + block
            + "\n    return 'PASS'\n}\n"
            "foreach ($a in @('h.example.io:14332','h.example.io:1','h.example.io:65535','h.example.io:65536','h.example.io:99999','h.example.io:0')) {\n"
            "    try { $r = CheckAddress $a; Write-Output ($a + ' => ' + $r) } catch { Write-Output ($a + ' => STOP') }\n"
            "}\n"
        )
        tmp = Path(tempfile.mkdtemp(prefix="perpl-portrange-"))
        try:
            path = tmp / "portrange.ps1"
            path.write_text(script, encoding="utf-8-sig")
            r = subprocess.run(
                [pwsh, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(path)],
                capture_output=True,
                text=True,
                timeout=120,
            )
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        out = r.stdout
        expected = {
            "h.example.io:14332": "PASS",
            "h.example.io:1": "PASS",
            "h.example.io:65535": "PASS",
            "h.example.io:65536": "STOP",
            "h.example.io:99999": "STOP",
            "h.example.io:0": "STOP",
        }
        for address, verdict in expected.items():
            line = [x for x in out.splitlines() if x.startswith(address + " =>")]
            assert line, (address, out)
            assert line[0] == address + " => " + verdict, (address, line[0])


class TestWrapperPassesAddressToAgent:
    """Обёртка службы: без переменной отказ, с переменной — --url."""

    def test_wrapper_reads_address_from_process_environment(self):
        t = _wrapper_text()
        assert (
            "[Environment]::GetEnvironmentVariable('NGROK_TCP_REMOTE_ADDR', 'Process')" in t
        ), "адрес читается из окружения службы, а не из файла на узле"
        command_lines = [
            line for line in t.splitlines() if line.strip() and not line.strip().startswith("#")
        ]
        assert command_lines, "в обёртке нет исполняемых строк"
        assert not [line for line in command_lines if "--remote-addr" in line], (
            "устаревший флаг не передаётся агенту: справка ngrok указывает --url"
        )
        assert '("tcp://" + $remoteAddr)' in t, "адрес уходит агенту в форме tcp://host:port"

    def run_wrapper(self, remote_addr):
        pwsh = _pwsh()
        if pwsh is None:
            pytest.skip("pwsh недоступен: командная строка агента не проверяется")
        if os.name == "nt":
            pytest.skip("подставной агент — исполняемый файл POSIX")

        tmp = Path(tempfile.mkdtemp(prefix="perpl-ngrok-"))
        try:
            args_file = tmp / "agent-args.txt"
            agent = tmp / "ngrok-bin"
            agent.write_text(
                "#!/bin/sh\n"
                f"printf '%s\\n' \"$@\" > '{args_file}'\n"
                "exit 0\n",
                encoding="ascii",
            )
            agent.chmod(0o755)

            script = tmp / "start-ngrok-fok.ps1"
            text = _wrapper_text()
            text = text.replace(
                "$root = 'C:\\Perpl_onprem'", f"$root = '{tmp}'"
            ).replace(
                "$ngrok = Join-Path $root 'ngrok\\ngrok.exe'",
                f"$ngrok = '{agent}'",
            )
            script.write_text(text, encoding="utf-8")
            assert f"$ngrok = '{agent}'" in text, "подстановка пути агента не удалась"

            env = dict(os.environ)
            env["NGROK_AUTHTOKEN"] = "probe-token-value"
            env.pop("NGROK_TCP_REMOTE_ADDR", None)
            if remote_addr is not None:
                env["NGROK_TCP_REMOTE_ADDR"] = remote_addr

            run = subprocess.run(
                [pwsh, "-NoProfile", "-File", str(script)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
                check=False,
                env=env,
            )
            output = (run.stdout or "") + (run.stderr or "")
            args = []
            if args_file.exists():
                args = [
                    line for line in args_file.read_text(encoding="utf-8").splitlines() if line
                ]
            return run.returncode, output, args
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_absent_address_stops_the_wrapper_with_a_named_error(self):
        # Блокер E, П32: случайный адрес больше не выдаётся молча. Обёртка обязана
        # отказать названной ошибкой и не запускать агент вовсе.
        rc, output, args = self.run_wrapper(None)
        assert rc != 0, output
        assert "NGROK_TCP_REMOTE_ADDR_NOT_SET" in output, output
        assert "provisioning fault" in output, output
        assert args == [], f"агент не должен запускаться без адреса: {args}"

    def test_empty_address_is_the_same_refusal(self):
        rc, output, args = self.run_wrapper("")
        assert rc != 0, output
        assert "NGROK_TCP_REMOTE_ADDR_NOT_SET" in output, output
        assert args == [], f"пустая переменная — тот же отказ: {args}"

    def test_present_address_goes_as_url(self):
        rc, output, args = self.run_wrapper("1.tcp.eu.ngrok.io:14332")
        assert rc == 0, output
        assert args[:2] == ["tcp", "5985"], args
        assert "--url" in args, f"адрес обязан уйти флагом --url: {args}"
        assert args[args.index("--url") + 1] == "tcp://1.tcp.eu.ngrok.io:14332", args
        assert "--remote-addr" not in args, args
        assert "--log-format" in args and "logfmt" in args, args

