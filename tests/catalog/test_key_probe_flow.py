"""perpl-key-probe: поток оформлен по образцу соседей, скриптовый вход не тронут.

Модуль читается как текст, а не импортируется: он тянет winreg и рассчитан на
узел Windows, поэтому импорт сломал бы прогон на другой платформе. Проверки
держат ровно то, ради чего модуль переведён в поток: декоратор с именем,
обёртка над main(), прежний режим --child и запись деплоймента в манифесте.
"""
import pytest
from pathlib import Path

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]
FLOW = REPO / "catalog" / "perpl-key-probe" / "flow.py"
MANIFEST = REPO / "prefect.yaml"


def test_flow_decorator_and_name():
    text = FLOW.read_text(encoding="utf-8")
    assert text.count('@flow(name="perpl-key-probe")') == 1
    assert "from prefect import flow" in text


def test_wrapper_calls_main():
    lines = FLOW.read_text(encoding="utf-8").splitlines()
    idx = lines.index('@flow(name="perpl-key-probe")')
    assert lines[idx + 1] == "def perpl_key_probe_flow():"
    assert lines[idx + 2] == "    main()"


def test_script_entry_unchanged():
    text = FLOW.read_text(encoding="utf-8")
    assert 'if __name__ == "__main__":\n    child() if "--child" in sys.argv else main()\n' in text


def test_manifest_has_deployment():
    text = MANIFEST.read_text(encoding="utf-8")
    assert "  - name: perpl-key-probe\n" in text
    assert "entrypoint: catalog/perpl-key-probe/flow.py:perpl_key_probe_flow\n" in text
    assert "#   perpl-asdoctor, perpl-engsvc, perpl-filehash, perpl-key-probe," not in text
