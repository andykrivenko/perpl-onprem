"""Каждая функция common.psm1, которую зовут снаружи модуля, обязана быть экспортирована.

Находка враждебного аудита P4E 01.01.2027 (блокер чистой установки):
Wait-PerplHttpAnswer и Grant-PerplServiceControl объявлены в common.psm1, но в
Export-ModuleMember их не было. Модули 09-engine, 09-limit, 09-bridge,
10-watchdogs и 11-tunnel зовут их как обычные команды — на узле это
«термин не распознан», то есть красный шаг, а не тонкость оформления.

Проверка машинная и общего вида: имена функций берутся из разбора самого
common.psm1, а «кого зовут снаружи» — из разбора вызовов в файлах, которые
подключают модуль. Список имён в тесте не зашит, поэтому новая функция без
экспорта попадёт в проверку сама.
"""

import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
FOK = REPO / "installer" / "fok"
COMMON = FOK / "common.psm1"

_BLOCK_COMMENT = re.compile(r"(?s)<#.*?#>")


def _defined_functions():
    text = COMMON.read_text(encoding="utf-8-sig")
    return re.findall(r"(?m)^function\s+([\w-]+)", text)


def _exported_functions():
    text = COMMON.read_text(encoding="utf-8-sig")
    m = re.search(r"(?s)Export-ModuleMember\s+-Function\s+(.*)", text)
    if not m:
        return []
    return re.findall(r"[\w-]+", m.group(1))


def _consumer_files():
    files = sorted((FOK / "modules").glob("*.ps1"))
    for name in ("uninstall-fok.ps1", "install-fok.ps1"):
        p = FOK / name
        if p.exists():
            files.append(p)
    return files


def _code_lines(path):
    """Строки кода без строчных и блочных комментариев: упоминание в комментарии — не вызов."""
    text = _BLOCK_COMMENT.sub("", path.read_text(encoding="utf-8-sig"))
    for i, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if stripped.startswith("#"):
            continue
        yield i, stripped


def _callers(names):
    hits = {}
    for path in _consumer_files():
        for lineno, line in _code_lines(path):
            for name in names:
                if re.search(r"(?<![\w-])" + re.escape(name) + r"(?![\w-])", line):
                    hits.setdefault(name, []).append("%s:%d" % (path.name, lineno))
    return hits


class TestCommonExports(unittest.TestCase):
    def test_the_parse_sees_the_module_functions(self):
        # Страховка от вырожденного разбора: модуль большой.
        self.assertGreater(len(_defined_functions()), 40, "разбор common.psm1 не видит функций")
        self.assertGreater(len(_exported_functions()), 30, "разбор Export-ModuleMember пуст")

    def test_every_function_called_from_outside_is_exported(self):
        defined = set(_defined_functions())
        exported = set(_exported_functions())
        hits = _callers(defined)
        missing = sorted(set(hits) - exported)
        detail = "; ".join("%s (%s)" % (n, ", ".join(hits[n][:3])) for n in missing)
        self.assertEqual(
            missing,
            [],
            "функции common.psm1 зовутся снаружи, но не экспортированы: " + detail,
        )

    def test_the_detector_finds_a_real_call(self):
        # Контроль: разбор вызовов обязан видеть хотя бы один настоящий вызов
        # экспортированной функции, иначе «нарушений нет» ничего не значит.
        defined = set(_defined_functions())
        hits = _callers(defined)
        self.assertTrue(hits, "разбор вызовов не нашёл ни одного обращения к common.psm1")


if __name__ == "__main__":
    unittest.main()
