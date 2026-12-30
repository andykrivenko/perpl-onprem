"""Коды возврата оркестратора установки: 0 зелено, 1 шаг упал, 2 отказ до шага.

Пробел раздела 8 регламента (пункт 3): раньше код был побочным следствием throw
и всегда 1, поэтому «не начинали» и «сломались на середине» по коду не
различались. Проверки держат три вещи: код 0 заявлен явно, размеченные отказы
ставят 2 и 1, а неразмеченная ошибка установку не останавливает — иначе правка
кода возврата меняла бы поведение установки.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INSTALL = ROOT / "installer" / "fok" / "install-fok.ps1"


class TestExplicitCodes:
    def text(self) -> str:
        return INSTALL.read_text(encoding="utf-8-sig")

    def test_zero_is_declared_explicitly_at_the_end(self):
        lines = [ln.strip() for ln in self.text().splitlines() if ln.strip()]
        self_lines = [ln for ln in lines if not ln.startswith("#")]
        assert self_lines[-1] == "exit 0", "успех заявляется явным кодом 0"

    def test_preconditions_mark_code_two(self):
        body = self.text().split("function Fail-BeforeStart {", 1)[1].split("\n}", 1)[0]
        assert "[int]$Code = 2" in body, "по умолчанию отказ предусловий даёт код 2"
        assert "$script:PerplFailCode = $Code" in body

    def test_step_failure_marks_code_one(self):
        t = self.text()
        assert "$script:PerplFailCode = 1" in t
        idx = t.index("$script:PerplFailCode = 1")
        assert "модуль $mod упал" in t[idx:], "метка 1 стоит перед отказом шага"

    def test_race_missing_module_after_rollback_is_code_one(self):
        t = self.text()
        assert 'Fail-BeforeStart "модуль не найден: $mod" -Code 1' in t, (
            "отказ после откатанного шага не должен выдавать себя за отказ до шага"
        )

    def test_trap_maps_codes_and_keeps_unmarked_errors_non_fatal(self):
        block = self.text().split("trap {", 1)[1].split("\n}", 1)[0]
        assert "$script:PerplFailCode -eq 2" in block
        assert "exit 2" in block
        assert "$script:PerplFailCode -eq 1" in block
        assert "exit 1" in block
        assert "continue" in block, (
            "неразмеченная ошибка раньше не останавливала установку: трап не должен её останавливать"
        )

    def test_code_zero_is_set_before_any_failure_path(self):
        t = self.text()
        assert "$script:PerplFailCode = 0" in t, "нулевая метка ставится до первого отказа"
        assert t.index("$script:PerplFailCode = 0") < t.index("trap {"), (
            "метка обнуляется до трапа, иначе код вернулся бы из прошлого отказа"
        )
