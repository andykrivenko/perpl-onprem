"""Адрес управляющего туннеля выбирается по зарезервированному адресу.

П38, вердикт P4E 30.12.2026. Модуль 11 брал первый туннель локального API
ngrok: `$endpoint = @($tunnels)[0].public_url`. На машине, где работает больше
одного агента ngrok (окно установки держит временного агента, у владельца
бывают свои), первый туннель списка не обязан быть туннелем службы, и в
`state\\ops\\fok-ngrok-endpoint.txt` молча попадал чужой адрес. Отличить такую
запись от успешной нельзя, а обнаруживается она потерей управления площадкой
после перезапуска.

Правило: адрес выбирается сверкой `public_url` с зарезервированным адресом из
конфигурации узла (`tunnel.tcp_remote_addr`); если совпадения нет — явный отказ
с перечнем найденных адресов, никакой записи в endpoint-файл.

Проверяется живьём под pwsh на настоящей функции из `installer/fok/common.psm1`
и статически по тексту модуля 11.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
COMMON = ROOT / "installer" / "fok" / "common.psm1"
MODULE = ROOT / "installer" / "fok" / "modules" / "11-tunnel.ps1"
RESERVED = "1.tcp.eu.ngrok.io:14332"
FOREIGN = "tcp://4.tcp.eu.ngrok.io:19999"


def module_text() -> str:
    return MODULE.read_text(encoding="utf-8-sig")


def common_text() -> str:
    return COMMON.read_text(encoding="utf-8-sig")


def _pwsh():
    found = shutil.which("pwsh")
    if found:
        return found
    fallback = Path("/tmp/pwsh/pwsh")
    if fallback.exists():
        return str(fallback)
    return None


def run_ps(tmp_path: Path, body: str):
    """Выполняет тело с импортированным common.psm1: код возврата и вывод."""
    pwsh = _pwsh()
    if not pwsh:
        pytest.skip("pwsh не найден: живой прогон невозможен")
    script = (
        "$ErrorActionPreference = 'Stop'\n"
        f"Import-Module '{COMMON}' -Force\n"
        + body
    )
    path = tmp_path / "probe.ps1"
    path.write_text(script, encoding="utf-8-sig", newline="\n")
    done = subprocess.run(
        [pwsh, "-NoProfile", "-File", str(path)],
        capture_output=True,
        text=True,
        timeout=180,
    )
    return done.returncode, (done.stdout or "") + (done.stderr or "")


def test_module_selects_tunnel_by_reserved_address() -> None:
    text = module_text()
    assert "Select-PerplTunnelAddress -Tunnels $seenTunnels -RemoteAddr $remoteAddr" in text, (
        "модуль 11 обязан выбирать туннель сверкой с зарезервированным адресом"
    )
    assert "@($tunnels)[0].public_url" not in text, (
        "первый туннель списка брать нельзя: он может принадлежать чужому агенту"
    )


def test_module_refuses_before_writing_endpoint_file() -> None:
    text = module_text()
    refusal = text.index("-ThrowIfUnmatched")
    write = text.index("fok-ngrok-endpoint.txt') -Value $endpoint")
    assert refusal < write, (
        "отказ при чужом туннеле обязан идти до записи endpoint-файла"
    )


def test_helper_is_exported_from_common() -> None:
    text = common_text()
    assert "function Select-PerplTunnelAddress {" in text, "помощник выбора не объявлен"
    tail = text[text.index("Export-ModuleMember -Function") :]
    assert "Select-PerplTunnelAddress" in tail, "помощник обязан быть в экспорте модуля"


def test_selection_picks_match_not_first_tunnel(tmp_path: Path) -> None:
    body = (
        "$tunnels = @(\n"
        f"  [pscustomobject]@{{ public_url = '{FOREIGN}' }}\n"
        f"  [pscustomobject]@{{ public_url = 'tcp://{RESERVED}' }}\n"
        ")\n"
        f"$got = Select-PerplTunnelAddress -Tunnels $tunnels -RemoteAddr '{RESERVED}'\n"
        'Write-Output ("addr=" + $got)\n'
    )
    code, out = run_ps(tmp_path, body)
    assert code == 0, out
    assert f"addr=tcp://{RESERVED}" in out, f"выбран не тот туннель: {out}"


def test_selection_ignores_case_of_the_address(tmp_path: Path) -> None:
    body = (
        "$tunnels = @(\n"
        f"  [pscustomobject]@{{ public_url = 'TCP://{RESERVED.upper()}' }}\n"
        ")\n"
        f"$got = Select-PerplTunnelAddress -Tunnels $tunnels -RemoteAddr '{RESERVED}'\n"
        'Write-Output ("addr=" + $got)\n'
    )
    code, out = run_ps(tmp_path, body)
    assert code == 0, out
    assert f"addr=TCP://{RESERVED.upper()}" in out, f"регистр адреса не учтён: {out}"


def test_selection_returns_nothing_for_foreign_tunnels(tmp_path: Path) -> None:
    body = (
        "$tunnels = @(\n"
        f"  [pscustomobject]@{{ public_url = '{FOREIGN}' }}\n"
        ")\n"
        f"$got = Select-PerplTunnelAddress -Tunnels $tunnels -RemoteAddr '{RESERVED}'\n"
        'Write-Output ("empty=" + [string]::IsNullOrEmpty($got))\n'
    )
    code, out = run_ps(tmp_path, body)
    assert code == 0, out
    assert "empty=True" in out, f"при чужом туннеле выбор обязан быть пустым: {out}"


def test_selection_returns_nothing_when_no_tunnels_yet(tmp_path: Path) -> None:
    body = (
        "$got = Select-PerplTunnelAddress -Tunnels @() -RemoteAddr " + f"'{RESERVED}'\n"
        'Write-Output ("empty=" + [string]::IsNullOrEmpty($got))\n'
    )
    code, out = run_ps(tmp_path, body)
    assert code == 0, out
    assert "empty=True" in out, f"пустой список не должен быть отказом на старте: {out}"


def test_selection_refuses_and_lists_found_addresses(tmp_path: Path) -> None:
    body = (
        "$tunnels = @(\n"
        f"  [pscustomobject]@{{ public_url = '{FOREIGN}' }}\n"
        ")\n"
        f"Select-PerplTunnelAddress -Tunnels $tunnels -RemoteAddr '{RESERVED}' -ThrowIfUnmatched | Out-Null\n"
        "Write-Output 'не отказал'\n"
    )
    code, out = run_ps(tmp_path, body)
    assert code != 0, f"чужой туннель обязан давать отказ, получено: {out}"
    assert FOREIGN in out, f"отказ обязан перечислить найденные адреса: {out}"
    assert "не отказал" not in out, "после отказа исполнение продолжаться не должно"
