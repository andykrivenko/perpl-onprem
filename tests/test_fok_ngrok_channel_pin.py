"""Пин ngrok в канале узла: источник один — манифест релизов.

Дефект D56: state/ops/fok-ngrok-channel.ps1 качал плавающий адрес stable и сверял
его по sha256, зашитому в сам файл. Манифест релизов при этом заперт на версию
3.39.11: архив 12257844 байт, sha256 699BBF19..., внутри ngrok.exe 33274696 байт,
sha256 D339BCBD... Плавающий архив stable на 01.01.2027 весил 12326476 байт с sha256
B0D75FED... и содержал ngrok.exe 32714056 байт, то есть сборку 3.39.17. Сверка по
зашитому отпечатку доказывала только то, что скачался сегодняшний плавающий архив,
и на узел попадала версия, отличная от версии установщика.

Утверждения этих тестов: в файле нет собственного отпечатка архива; пин читается из
releases/manifest.json, запись ngrok должна быть locked и содержать адрес, размер и
sha256 архива и размер и sha256 самого ngrok.exe; архив и бинарник сверяются по паре
размер+sha256; запасной путь строится из версии пина, а плавающий актив stable
источником не считается и отказ называет недостающий версионированный актив.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHANNEL = ROOT / "state" / "ops" / "fok-ngrok-channel.ps1"
MANIFEST = ROOT / "releases" / "manifest.json"


def _pwsh() -> str | None:
    """Путь к PowerShell 7, если он есть в окружении прогона тестов."""
    import shutil

    found = shutil.which("pwsh")
    if found:
        return found
    fallback = Path("/tmp/pwsh/pwsh")
    return str(fallback) if fallback.exists() else None


def _script_text() -> str:
    return CHANNEL.read_text(encoding="utf-8-sig")


def _function_block(name: str) -> str:
    """Текст одной функции из файла канала, от объявления до закрывающей скобки."""
    text = _script_text()
    declaration = "function " + name + " {"
    assert declaration in text, "нет функции " + name
    start = text.index(declaration)
    rest = text[start + 1 :]
    end = rest.index("\n}\n") + 3
    return text[start : start + 1 + end]


def _run_ps(source: str) -> str:
    pwsh = _pwsh()
    if not pwsh:
        raise unittest.SkipTest("pwsh не найден в окружении")
    with tempfile.TemporaryDirectory() as tmp:
        script = Path(tmp) / "harness.ps1"
        script.write_text(source, encoding="utf-8-sig")
        done = subprocess.run(
            [pwsh, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script)],
            capture_output=True,
            text=True,
            timeout=180,
        )
        return done.stdout + done.stderr


class NgrokChannelPinSourceTests(unittest.TestCase):
    """Пин канала берётся из манифеста, своего отпечатка в файле нет."""

    def test_no_archive_hash_is_written_into_the_file(self) -> None:
        text = _script_text()
        self.assertEqual([], re.findall(r"[0-9A-Fa-f]{64}", text))
        self.assertNotIn("$expectedSha256", text)

    def test_pin_is_read_from_the_release_manifest(self) -> None:
        text = _script_text()
        self.assertIn("releases/manifest.json", text)
        self.assertIn("function Get-PerplNgrokPin", text)
        self.assertIn("$manifest.entries.ngrok", text)
        self.assertIn("Get-PerplNgrokPin -ManifestUrl $ManifestUrl", text)
        for field in ("archive_url", "archive_size_bytes", "archive_sha256", "size_bytes", "sha256"):
            self.assertIn("'" + field + "'", text)
        self.assertIn("Invoke-RestMethod -Uri $ManifestUrl", text)

    def test_manifest_entry_must_be_locked(self) -> None:
        text = _script_text()
        self.assertIn("[string]$entry.version_status -ne 'locked'", text)
        self.assertIn("'ngrok entry is not locked: '", text)
        self.assertIn("'ngrok pin has no '", text)

    def test_the_floating_stable_address_is_not_a_download_source(self) -> None:
        text = _script_text()
        self.assertNotIn("bin.equinox.io/c/bNyj1mQVY4c", text)
        self.assertNotIn("ngrok-v3-stable-windows-amd64.zip'", text)
        downloads = [line.strip() for line in text.splitlines() if "Invoke-WebRequest -Uri" in line]
        self.assertTrue(downloads)
        for line in downloads:
            self.assertNotIn("stable", line)
        self.assertIn("Invoke-WebRequest -Uri $Pin.archive_url", text)

    def test_archive_and_binary_are_verified_by_size_and_sha256(self) -> None:
        text = _script_text()
        self.assertIn("function Assert-PerplNgrokFile", text)
        self.assertIn("(Get-Item -LiteralPath $Path).Length", text)
        self.assertIn("Get-FileHash -LiteralPath $Path -Algorithm SHA256", text)
        self.assertIn("-Size $Pin.archive_size -Sha256 $Pin.archive_sha256 -What 'ngrok archive'", text)
        self.assertIn("-Size $pin.exe_size -Sha256 $pin.exe_sha256 -What 'ngrok.exe'", text)

    def test_fallback_asset_is_built_from_the_pinned_version(self) -> None:
        text = _script_text()
        self.assertIn("$asset = 'ngrok-v3-' + $Pin.version + '-windows-amd64.zip'", text)
        self.assertIn("releases/download/binaries-v1/' + $asset", text)
        self.assertIn("' not available: '", text)
        self.assertIn("is not a pin", text)
        self.assertIn("needs a decision from the architect", text)

    def test_manifest_pin_matches_the_documented_shape(self) -> None:
        """Манифест в репозитории действительно несёт закрытый пин, который читает канал."""
        data = json.loads(MANIFEST.read_text(encoding="utf-8"))
        entry = data["entries"]["ngrok"]
        self.assertEqual("locked", entry["version_status"])
        self.assertTrue(entry["archive_url"].startswith("https://bin.equinox.io/a/"))
        self.assertEqual(12257844, entry["archive_size_bytes"])
        self.assertEqual(
            "699BBF1932EC43A573B764BD03E6568EFA2C4E45955EB3CC2089C19BB4BE4464",
            entry["archive_sha256"].upper(),
        )
        self.assertEqual(33274696, entry["size_bytes"])
        self.assertEqual(
            "D339BCBD0713233337E860163F5249EEA679CF26750A5700510DBC241D201748",
            entry["sha256"].upper(),
        )


class NgrokChannelPinLiveTests(unittest.TestCase):
    """Живая проверка чтения пина и сверки файла на настоящих размерах и хэшах."""

    def _pin_source(self) -> str:
        return _function_block("Get-PerplNgrokPin")

    def _assert_source(self) -> str:
        return _function_block("Assert-PerplNgrokFile")

    def _read_pin(self, entry: dict | None, *, entries: bool = True) -> str:
        with tempfile.TemporaryDirectory() as tmp:
            manifest = Path(tmp) / "manifest.json"
            payload = {"manifest_version": 1, "entries": {}}
            if entries and entry is not None:
                payload["entries"] = {"ngrok": entry}
            manifest.write_text(json.dumps(payload), encoding="utf-8")
            source = (
                "$ErrorActionPreference = 'Stop'\n"
                "function Say([string]$m) { }\n"
                "function Fail([string]$m) { Write-Output ('FAILED ' + $m); exit 1 }\n"
                "function Invoke-RestMethod { param($Uri, [switch]$UseBasicParsing, $TimeoutSec) "
                "return (Get-Content -Raw -LiteralPath $env:PERPL_TEST_MANIFEST | ConvertFrom-Json) }\n"
                "$env:PERPL_TEST_MANIFEST = '" + str(manifest).replace("'", "''") + "'\n"
                + self._pin_source()
                + "\n$pin = Get-PerplNgrokPin -ManifestUrl 'https://example.invalid/manifest.json'\n"
                "Write-Output ('PIN=' + $pin.version + '|' + $pin.archive_size + '|' + $pin.archive_sha256"
                " + '|' + $pin.exe_size + '|' + $pin.exe_sha256 + '|' + $pin.archive_url)\n"
            )
            return _run_ps(source)

    def _check_file(
        self,
        content: bytes,
        *,
        size: int,
        sha256: str,
        what: str = "ngrok archive",
    ) -> str:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "file.bin"
            target.write_bytes(content)
            source = (
                "$ErrorActionPreference = 'Stop'\n"
                "function Say([string]$m) { }\n"
                "function Fail([string]$m) { Write-Output ('FAILED ' + $m); exit 1 }\n"
                + self._assert_source()
                + "\nAssert-PerplNgrokFile -Path '" + str(target).replace("'", "''") + "'"
                " -Size " + str(size) + " -Sha256 '" + sha256 + "' -What '" + what + "'\n"
                "Write-Output 'ACCEPTED'\n"
            )
            return _run_ps(source)

    def test_channel_file_parses_without_errors(self) -> None:
        """Файл канала разбирается парсером PowerShell без ошибок синтаксиса."""
        out = _run_ps(
            "$errors = $null\n"
            "[System.Management.Automation.Language.Parser]::ParseFile('"
            + str(CHANNEL).replace("'", "''")
            + "', [ref]$null, [ref]$errors) | Out-Null\n"
            "Write-Output ('SYNTAX_ERRORS=' + $errors.Count)\n"
            "$errors | ForEach-Object { Write-Output ('E line ' + $_.Extent.StartLineNumber + ': ' + $_.Message) }\n"
        )
        self.assertIn("SYNTAX_ERRORS=0", out)

    def test_pin_is_read_with_locked_entry(self) -> None:
        out = self._read_pin(
            {
                "version": "3.39.11",
                "version_status": "locked",
                "archive_url": "https://bin.equinox.io/a/P2eJimSQ97/ngrok-v3-3.39.11-windows-amd64.zip",
                "archive_size_bytes": 12257844,
                "archive_sha256": "699bbf1932ec43a573b764bd03e6568efa2c4e45955eb3cc2089c19bb4be4464",
                "size_bytes": 33274696,
                "sha256": "d339bcbd0713233337e860163f5249eea679cf26750a5700510dbc241d201748",
            }
        )
        self.assertIn(
            "PIN=3.39.11|12257844|699BBF1932EC43A573B764BD03E6568EFA2C4E45955EB3CC2089C19BB4BE4464"
            "|33274696|D339BCBD0713233337E860163F5249EEA679CF26750A5700510DBC241D201748"
            "|https://bin.equinox.io/a/P2eJimSQ97/ngrok-v3-3.39.11-windows-amd64.zip",
            out,
        )

    def test_pin_refuses_unlocked_entry(self) -> None:
        out = self._read_pin(
            {
                "version": "3.39.11",
                "version_status": "floating",
                "archive_url": "https://bin.equinox.io/a/P2eJimSQ97/ngrok-v3-3.39.11-windows-amd64.zip",
                "archive_size_bytes": 1,
                "archive_sha256": "aa",
                "size_bytes": 1,
                "sha256": "bb",
            }
        )
        self.assertIn("FAILED ngrok entry is not locked: floating", out)
        self.assertNotIn("PIN=", out)

    def test_pin_refuses_entry_without_archive_hash(self) -> None:
        out = self._read_pin(
            {
                "version": "3.39.11",
                "version_status": "locked",
                "archive_url": "https://bin.equinox.io/a/P2eJimSQ97/ngrok-v3-3.39.11-windows-amd64.zip",
                "archive_size_bytes": 12257844,
                "size_bytes": 33274696,
                "sha256": "d339bcbd0713233337e860163f5249eea679cf26750a5700510dbc241d201748",
            }
        )
        self.assertIn("FAILED ngrok pin has no archive_sha256", out)

    def test_pin_refuses_manifest_without_ngrok_entry(self) -> None:
        out = self._read_pin(None, entries=False)
        self.assertIn("FAILED pin source has no ngrok entry", out)

    def test_file_is_accepted_on_matching_size_and_hash(self) -> None:
        content = b"ngrok-pin-proof" * 100
        out = self._check_file(
            content,
            size=len(content),
            sha256=hashlib.sha256(content).hexdigest().upper(),
        )
        self.assertIn("ACCEPTED", out)
        self.assertNotIn("FAILED", out)

    def test_file_is_refused_on_size_mismatch(self) -> None:
        content = b"ngrok-pin-proof" * 100
        out = self._check_file(
            content,
            size=len(content) + 1,
            sha256=hashlib.sha256(content).hexdigest().upper(),
        )
        self.assertIn("FAILED ngrok archive size mismatch: pin " + str(len(content) + 1), out)
        self.assertNotIn("ACCEPTED", out)

    def test_file_is_refused_on_hash_mismatch(self) -> None:
        content = b"ngrok-pin-proof" * 100
        out = self._check_file(
            content,
            size=len(content),
            sha256="0" * 64,
        )
        self.assertIn("FAILED ngrok archive sha256 mismatch: pin " + "0" * 64, out)
        self.assertNotIn("ACCEPTED", out)


if __name__ == "__main__":
    unittest.main()
