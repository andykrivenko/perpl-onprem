"""Снятие остатка регистрации Python работает, когда каталога releases\\python нет.

Находка враждебного аудита P4E 01.01.2027 (Б7): после снятия установки в реестре
остаётся регистрация Python, а каталог releases\\python удалён. Повторная
установка зовёт Clear-PerplPythonRegistryLeftover, тот — Invoke-PerplPythonRegistryRemoval,
и msiexec запускался с рабочим каталогом $PyDir, которого уже нет: запуск падает
на «недопустимое имя каталога» ещё до msiexec, а ремонт /fa, который вернул бы
файлы, так и не происходит. Переустановка на таком узле краснеет.

Проверка живая: на подставной регистрации и подставном Runner видно, с каким
рабочим каталогом идут вызовы msiexec. Runner «ремонтирует» — создаёт python.exe,
как это делает настоящий msiexec /fa.
"""

import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PYTHON_MODULE = REPO / "installer" / "fok" / "modules" / "02-python.ps1"

START = "function Get-PerplPythonBundleCandidates {"
END = "function Clear-PerplPythonRegistryLeftover {"


def _pwsh():
    import shutil

    found = shutil.which("pwsh")
    if found:
        return found
    fallback = Path("/tmp/pwsh/pwsh")
    return str(fallback) if fallback.exists() else None


def _ps_literal(value) -> str:
    return "'" + str(value).replace("'", "''") + "'"


class TestPythonRegistryLeftoverWithoutDirectory(unittest.TestCase):
    def test_the_removal_runs_msiexec_from_an_existing_directory(self):
        pwsh = _pwsh()
        if not pwsh:
            self.skipTest("pwsh не найден")
        source = PYTHON_MODULE.read_text(encoding="utf-8-sig")
        slice_ = source[source.index(START):source.index(END)]
        self.assertIn("function Invoke-PerplPythonRegistryRemoval {", slice_)
        with tempfile.TemporaryDirectory() as td:
            py_dir = Path(td) / "releases" / "python"  # каталога нет: как после снятия
            self.assertFalse(py_dir.exists())
            script = (
                "$ErrorActionPreference = 'Stop'\n"
                "function global:Get-PerplMsiexecPath { return 'msiexec.exe' }\n"
                "$pyDir = " + _ps_literal(py_dir) + "\n"
                "$regs = @(\n"
                "    [pscustomobject]@{ kind = 'msi'; name = 'Python 3.13.7 Core'; code = '{11111111-1111-1111-1111-111111111111}'; install_path = $pyDir },\n"
                "    [pscustomobject]@{ kind = 'msi'; name = 'Python 3.13.7 Exe'; code = '{22222222-2222-2222-2222-222222222222}'; install_path = $pyDir }\n"
                ")\n"
                "$global:calls = @()\n"
                "$runner = {\n"
                "    param($FilePath, $Arguments, $WorkDir, $Timeout)\n"
                "    $global:calls += ('CALL=' + $Arguments + ';WD=' + $WorkDir + ';WD_OK=' + [bool](Test-Path -LiteralPath $WorkDir))\n"
                "    if ($Arguments -like '/fa*') {\n"
                "        $null = New-Item -ItemType Directory -Path $pyDir -Force\n"
                "        Set-Content -LiteralPath (Join-Path $pyDir 'python.exe') -Value 'stub'\n"
                "    }\n"
                "    return $null\n"
                "}\n"
                + slice_ +
                "\n$res = @(Invoke-PerplPythonRegistryRemoval -PyDir $pyDir -Version '3.13.7' -Registrations $regs -Runner $runner -PackageCache @())\n"
                "foreach ($c in $global:calls) { $c }\n"
                "'RESULT=' + ($res -join ',')\n"
                "'PYEXE=' + [bool](Test-Path -LiteralPath (Join-Path $pyDir 'python.exe'))\n"
            )
            path = Path(td) / "run.ps1"
            path.write_text(script, encoding="utf-8")
            out = subprocess.run(
                [pwsh, "-NoProfile", "-NonInteractive", "-File", str(path)],
                capture_output=True,
                text=True,
                timeout=180,
            )
        text = (out.stdout or "") + (out.stderr or "")
        calls = [line for line in (out.stdout or "").splitlines() if line.startswith("CALL=")]
        self.assertTrue(calls, "Runner не вызван ни разу: " + text[-800:])
        self.assertIn("RESULT=", out.stdout or "", "снятие остатка не дошло до конца: " + text[-800:])
        self.assertIn("PYEXE=True", out.stdout or "", "ремонт не сработал: " + text[-800:])
        missing = [c for c in calls if "WD_OK=True" not in c]
        self.assertEqual(
            missing,
            [],
            "msiexec запускается с несуществующим рабочим каталогом: " + "; ".join(missing),
        )
        self.assertFalse(any(str(py_dir) == c.split(";WD=", 1)[1].split(";", 1)[0] for c in calls),
                         "рабочий каталог по-прежнему каталог удалённого python")
        repair = [c for c in calls if c.startswith("CALL=/fa")]
        uninstall = [c for c in calls if c.startswith("CALL=/x ")]
        self.assertEqual(len(repair), 2, "ремонт обязан идти по обоим продуктам: " + "; ".join(calls))
        self.assertEqual(len(uninstall), 2, "деинсталляция после ремонта не прошла: " + "; ".join(calls))

    def test_the_reason_is_written_in_the_code(self):
        t = PYTHON_MODULE.read_text(encoding="utf-8-sig")
        start = t.index("function Invoke-PerplPythonRegistryRemoval {")
        body = t[start:t.index("function Clear-PerplPythonRegistryLeftover {")]
        self.assertIn("if (-not (Test-Path -LiteralPath $workDir)) {", body,
                      "выбор рабочего каталога не проверяет его существование")
        self.assertIn("foreach ($fallback in @($env:SystemRoot, $env:TEMP, (Get-Location).Path))", body,
                      "нет запасных существующих каталогов на случай снятого releases\\python")
        # Рабочий каталог msiexec берётся из выбора, а не из каталога python напрямую.
        self.assertEqual(body.count("-WorkingDirectory $workDir"), 2,
                         "вызов msiexec идёт с каталогом python, которого может не быть")


if __name__ == "__main__":
    unittest.main()
