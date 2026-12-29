"""Ворота CI: поиск секретов в рабочем дереве репозитория.

Запускается воркфлоу secret-scan на каждый пуш и каждый pull request. Сканеры
те же и тех же версий, что у cred-scan на узле: Gitleaks и TruffleHog из
catalog/cred-scan/scanners.json, установка штатной функцией
cred_scan_scanners.install со сверкой SHA256 архива.

Отличие от потока Prefect в одном: здесь нет Prefect, каталога state и отчёта.
Нужен только код возврата, чтобы ворота краснели по находке.

Коды возврата:
    0 — находок нет, ворота зелёные
    1 — есть находки, ворота красные
    2 — сканер не отработал, проход неполный; это тоже красное, но по другой
        причине, и в выводе сказано, по какой

Значения ключей не печатаются ни при каком коде возврата: только путь
относительно корня, номер строки, вид находки и состояние проверки живости.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cred_scan_scanners as scanners  # noqa: E402

ROOT = Path(os.environ.get("PERPL_ROOT") or Path(__file__).resolve().parents[2])


def relative(path: str, root: Path) -> str:
    """Путь в выводе — от корня, чтобы отчёт не зависел от машины."""
    try:
        return str(Path(path).relative_to(root))
    except ValueError:
        return path


def main() -> int:
    config = scanners.load_config()
    total = 0
    for name, run in (("gitleaks", scanners.run_gitleaks), ("trufflehog", scanners.run_trufflehog)):
        try:
            found = run(ROOT, config)
        except scanners.ScannerError as exc:
            # Отсутствие сканера, его сбой или неполный проход — не «чисто».
            print(f"{name}: проход не состоялся, {exc}")
            print("находки секретов: проверить не удалось, ворота красные")
            return 2
        for item in found:
            state = f" [{item['state']}]" if item.get("state") else ""
            print(f"{relative(item['path'], ROOT)}:{item['line']} {item['kind']}{state}")
        print(f"{name}: находок {len(found)}")
        total += len(found)
    if total:
        print(f"находки секретов: {total}, ворота красные")
        return 1
    print("находки секретов: 0, ворота зелёные")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
