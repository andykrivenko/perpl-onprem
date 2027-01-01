"""Параметры функций установщика FOK не совпадают с защищёнными переменными.

Находка враждебного аудита P4E 01.01.2027 (блокер после шага 07): у
Get-PerplPrefectClientEnv в 08-prefect.ps1 параметр назывался $Home, а $HOME —
защищённая автоматическая переменная PowerShell. Любой вызов такой функции
падает с «Cannot overwrite variable Home because it is read-only or constant»,
и чистая установка краснеет на шаге 08, хотя ни один другой шаг к этому
отношения не имеет.

Проверка машинная и общая: разбираются ВСЕ блоки param() всех файлов
установщика, и ни одно имя параметра не должно попадать в список защищённых
имён. Список не выдуман: живая проба pwsh подтверждает, что каждое имя из
списка действительно нельзя объявить параметром.
"""

import re
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
FOK = REPO / "installer" / "fok"

# Защищённые (автоматические и постоянные) переменные PowerShell, которые
# отказываются быть параметром функции. Живая проба: param($Имя) отвергается
# с «Cannot overwrite variable ... because it is read-only or constant».
PROTECTED = (
    "EnabledExperimentalFeatures",
    "ExecutionContext",
    "HOME",
    "Host",
    "IsCoreCLR",
    "IsLinux",
    "IsMacOS",
    "IsWindows",
    "PID",
    "PSCulture",
    "PSEdition",
    "PSHOME",
    "PSUICulture",
    "PSVersionTable",
    "ShellId",
    "false",
    "null",
    "true",
)

# Имя, которого в списке заведомо нет: контроль живого зонда, чтобы «всё
# запрещено» не проходило за доказательство.
CONTROL_ALLOWED = "PrefectHome"

_ATTR = r"(?:\[(?:[^\[\]]|\[[^\[\]]*\])*\]\s*)*"
_SEGMENT_NAME = re.compile(r"\s*(?:#[^\n]*\n\s*)*" + _ATTR + r"\$(\w+)")


def _strip_strings(text):
    """Гасит содержимое строковых литералов, чтобы скобки в строках не рвали баланс."""
    out = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "'":
            out.append(" ")
            i += 1
            while i < n:
                if text[i] == "'":
                    if i + 1 < n and text[i + 1] == "'":
                        out.append(" ")
                        i += 2
                        continue
                    i += 1
                    break
                out.append(" ")
                i += 1
            continue
        if ch == '"':
            out.append(" ")
            i += 1
            while i < n:
                if text[i] == "`":
                    out.append(" ")
                    i += 2
                    continue
                if text[i] == '"':
                    i += 1
                    break
                out.append(" ")
                i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _blank(match):
    """Гасит совпадение пробелами, сохраняя переводы строк и длину текста."""
    return "".join(ch if ch == "\n" else " " for ch in match.group(0))


def _strip_comments(text):
    """Гасит комментарии: упоминание имени в комментарии — не объявление параметра."""
    text = re.sub(r"(?s)<#.*?#>", _blank, text)
    return re.sub(r"(?m)#[^\n]*", _blank, text)


def _param_blocks(text):
    """Возвращает содержимое всех блоков param(...) файла."""
    clean = _strip_comments(_strip_strings(text))
    blocks = []
    for m in re.finditer(r"(?i)\bparam\s*\(", clean):
        start = m.end() - 1
        depth = 0
        i = start
        while i < len(clean):
            if clean[i] == "(":
                depth += 1
            elif clean[i] == ")":
                depth -= 1
                if depth == 0:
                    blocks.append(clean[start + 1:i])
                    break
            i += 1
    return blocks


def _split_top_level(body):
    parts = []
    depth = 0
    cur = []
    for ch in body:
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append("".join(cur))
            cur = []
            continue
        cur.append(ch)
    parts.append("".join(cur))
    return [p for p in parts if p.strip()]


def _param_names(text):
    names = []
    for block in _param_blocks(text):
        for seg in _split_top_level(block):
            m = _SEGMENT_NAME.match(seg)
            if m:
                names.append(m.group(1))
    return names


def _installer_files():
    files = sorted(FOK.rglob("*.ps1")) + sorted(FOK.rglob("*.psm1"))
    return [f for f in files if f.is_file()]


def _pwsh():
    import shutil

    found = shutil.which("pwsh")
    if found:
        return found
    fallback = Path("/tmp/pwsh/pwsh")
    if fallback.exists():
        return str(fallback)
    return None


class TestNoProtectedParameterNames(unittest.TestCase):
    def test_the_scan_reads_every_parameter_of_the_installer(self):
        # Страховка от вырожденного разбора: установщик большой, параметров много.
        total = 0
        for f in _installer_files():
            total += len(_param_names(f.read_text(encoding="utf-8-sig")))
        self.assertGreater(total, 200, "разбор param() не видит параметров установщика")

    def test_the_scan_sees_the_known_names(self):
        # Разбор обязан узнавать имя и в простой форме, и с атрибутами, и с
        # значением по умолчанию: иначе «ноль нарушений» ничего не доказывает.
        sample = (
            "function f {\n"
            "    param(\n"
            "        [Parameter(Mandatory=$true)][string]$ApiUrl,\n"
            "        [string[]]$PackageCache = @(),\n"
            "        [switch]$FailExport,\n"
            "        [string]$Root = $env:SystemRoot\n"
            "    )\n"
            "}\n"
        )
        self.assertEqual(
            _param_names(sample),
            ["ApiUrl", "PackageCache", "FailExport", "Root"],
        )

    def test_no_installer_parameter_is_a_protected_variable(self):
        protected = {p.lower() for p in PROTECTED}
        found = []
        for f in _installer_files():
            text = f.read_text(encoding="utf-8-sig")
            for name in _param_names(text):
                if name.lower() in protected:
                    found.append("%s:$%s" % (f.relative_to(REPO).as_posix(), name))
        self.assertEqual(
            found,
            [],
            "параметры с защищёнными именами PowerShell: " + ", ".join(found),
        )


class TestProtectedListIsLive(unittest.TestCase):
    """Список защищённых имён подтверждается живой пробой pwsh, а не памятью."""

    def setUp(self):
        self.pwsh = _pwsh()
        if not self.pwsh:
            self.skipTest("pwsh не найден")

    def _probe(self, names):
        lines = []
        for n in names:
            lines.append("$n = '%s'" % n)
            lines.append("try { $null = & ([scriptblock]::Create('function f { param($' + $n + ') }; $null = f')); 'OK=' + $n } catch { 'FAIL=' + $n }")
        script = "\n".join(lines) + "\n"
        with tempfile.NamedTemporaryFile("w", suffix=".ps1", delete=False, encoding="utf-8") as fh:
            fh.write(script)
            path = fh.name
        out = subprocess.run(
            [self.pwsh, "-NoProfile", "-NonInteractive", "-File", path],
            capture_output=True,
            text=True,
            timeout=180,
        )
        Path(path).unlink(missing_ok=True)
        result = {}
        for line in (out.stdout or "").splitlines():
            line = line.strip()
            if "=" in line and line.split("=", 1)[0] in ("OK", "FAIL"):
                key, name = line.split("=", 1)
                result[name] = key
        return result, out

    def test_every_listed_name_is_really_protected(self):
        result, out = self._probe(PROTECTED)
        missing = [n for n in PROTECTED if result.get(n) != "FAIL"]
        self.assertEqual(
            missing,
            [],
            "имена не подтверждены живой пробой как защищённые: %s (stderr: %s)"
            % (", ".join(missing), (out.stderr or "").strip()[:400]),
        )

    def test_the_probe_accepts_an_ordinary_name(self):
        result, _ = self._probe([CONTROL_ALLOWED])
        self.assertEqual(result.get(CONTROL_ALLOWED), "OK")


if __name__ == "__main__":
    unittest.main()
