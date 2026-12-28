"""Обвязка готовых сканеров секретов для cred-scan: Gitleaks и TruffleHog.

Gitleaks ищет ключи по правилам, TruffleHog дополнительно спрашивает у
сервиса-владельца, принимает ли он найденный ключ. Значения ключей живут только
в памяти процесса: в результат попадают путь, строка, вид и состояние.

Установка закреплённых версий в tools/ (уже стоящая нужная версия не трогается):
    python catalog/cred-scan/cred_scan_scanners.py install
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

CONFIG_PATH = Path(__file__).resolve().with_name("scanners.json")

ALIVE = "alive"                # сервис принял ключ
DEAD = "dead"                  # сервис явно ответил 401
REJECTED = "not_confirmed"     # TruffleHog не подтвердил ключ, причина не различима
UNKNOWN = "unknown"            # проверка не состоялась: сеть, лимит, сбой сервиса
ABSENT = "absent"              # переменной нет в окружении процесса
UNRECOGNIZED = "unrecognized"  # значение не похоже на ключ известного вида


class ScannerError(RuntimeError):
    """Сканер не отработал; молчать об этом нельзя, иначе «чисто» будет ложным."""


def load_config(path: Path = CONFIG_PATH) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def find_binary(name: str, root: Path, config: dict) -> str:
    """Порядок: переменная окружения, затем tools/ экземпляра, затем PATH."""
    override = os.environ.get(config["scanners"][name]["bin_env"], "").strip()
    if override:
        if Path(override).is_file():
            return override
        raise ScannerError(f"{name}: файл из {config['scanners'][name]['bin_env']} не найден")
    local = root / "tools" / (name + (".exe" if os.name == "nt" else ""))
    if local.is_file():
        return str(local)
    found = shutil.which(name)
    if found:
        return found
    raise ScannerError(f"{name}: не установлен (нет в tools/ и в PATH)")


def exclude_patterns(config: dict) -> list[str]:
    """Регулярные выражения RE2 для путей относительно корня, для обеих ОС."""
    sep = r"[\\/]"
    names = list(config["exclude_dirs"]) + list(config["exclude_paths"])
    return [
        "(?i)(^|" + sep + ")" + sep.join(re.escape(p) for p in name.split("/")) + "(" + sep + "|$)"
        for name in names
    ]


def _run(name: str, args: list[str], config: dict, **kwargs) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(args, capture_output=True, encoding="utf-8", errors="replace",
                              timeout=config["timeout_seconds"], **kwargs)
    except (OSError, subprocess.TimeoutExpired) as exc:
        # Без "from exc": в исключении остались бы ввод и вывод сканера.
        raise ScannerError(f"{name}: {exc.__class__.__name__}") from None


def run_gitleaks(root: Path, config: dict) -> list[dict]:
    binary = find_binary("gitleaks", root, config)
    with tempfile.TemporaryDirectory() as tmp:
        cfg, report = Path(tmp) / "gitleaks.toml", Path(tmp) / "report.json"
        paths = ",\n".join("'''" + p + "'''" for p in exclude_patterns(config))
        cfg.write_text("[extend]\nuseDefault = true\n\n[[allowlists]]\npaths = [\n" + paths + "\n]\n",
                       encoding="utf-8")
        proc = _run("gitleaks", [binary, "dir", ".", "--config", str(cfg), "--no-banner", "--redact",
                                 "--exit-code", "0", "--report-format", "json",
                                 "--report-path", str(report)], config, cwd=root)
        if proc.returncode != 0 or not report.is_file():
            raise ScannerError(f"gitleaks: код выхода {proc.returncode}")
        items = json.loads(report.read_text(encoding="utf-8") or "[]") or []
    return [{"path": str(root / i["File"]), "line": i["StartLine"], "kind": "gitleaks:" + i["RuleID"]}
            for i in items]


def _trufflehog(root: Path, config: dict, args: list[str], **kwargs) -> list[dict]:
    binary = find_binary("trufflehog", root, config)
    proc = _run("trufflehog", [binary, *args, "--json", "--no-update", "--fail-on-scan-errors",
                               "--results=verified,unverified,unknown",
                               *config.get("trufflehog_args", [])], config, **kwargs)
    if proc.returncode != 0:
        raise ScannerError(f"trufflehog: код выхода {proc.returncode}, проход неполный")
    try:
        rows = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
    except ValueError:
        raise ScannerError("trufflehog: вывод не разобран") from None
    return [r for r in rows if "DetectorName" in r]


def _state(row: dict) -> str:
    if row.get("Verified"):
        return ALIVE
    return UNKNOWN if row.get("VerificationError") else REJECTED


def run_trufflehog(root: Path, config: dict) -> list[dict]:
    with tempfile.TemporaryDirectory() as tmp:
        exclude = Path(tmp) / "exclude.txt"
        exclude.write_text("\n".join(exclude_patterns(config)) + "\n", encoding="utf-8")
        rows = _trufflehog(root, config, ["filesystem", ".", "--exclude-paths", str(exclude)], cwd=root)
    out = []
    for r in rows:
        where = r["SourceMetadata"]["Data"]["Filesystem"]
        out.append({"path": str(root / where["file"]), "line": where.get("line", 0),
                    "kind": "trufflehog:" + r["DetectorName"], "state": _state(r)})
    return out


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Ключ не должен уйти на другой адрес вслед за перенаправлением."""

    def redirect_request(self, *args, **kwargs):
        return None


def confirm(url: str, value: str) -> str:
    """Отличить мёртвый ключ от сбоя сервиса: мёртв только при явном 401.

    Нужно потому, что детектор GitHub в TruffleHog 3.101.0 одинаково отдаёт
    Verified=false и на 401, и на 403/429/5xx.
    """
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + value,
                                               "User-Agent": "perpl-cred-scan"})
    try:
        with urllib.request.build_opener(_NoRedirect).open(req, timeout=20):
            return ALIVE
    except urllib.error.HTTPError as exc:
        return DEAD if exc.code == 401 else UNKNOWN
    except (OSError, ValueError):
        return UNKNOWN


def check_env_keys(root: Path, config: dict) -> list[dict]:
    """Живы ли ключи, выданные процессу хранилищем через окружение.

    Значение передаётся сканеру через stdin: его нет ни в аргументах, ни на диске.
    """
    out = []
    for key in config["env_keys"]:
        name, value = key["name"], os.environ.get(key["name"], "").strip()
        if not value:
            out.append({"name": name, "state": ABSENT})
            continue
        rows = [r for r in _trufflehog(root, config, ["stdin"], input=f"{name}={value}\n")
                if r.get("Raw") == value]
        states = {_state(r) for r in rows}
        if not rows:
            state = UNRECOGNIZED
        elif ALIVE in states:
            state = ALIVE
        elif REJECTED in states and key.get("confirm_url"):
            state = confirm(key["confirm_url"], value)
        else:
            state = REJECTED if REJECTED in states else UNKNOWN
        out.append({"name": name, "state": state})
    return out


def _installed_version(binary: str) -> str:
    arg = "version" if "gitleaks" in Path(binary).name else "--version"
    try:
        proc = subprocess.run([binary, arg], capture_output=True, encoding="utf-8",
                              errors="replace", timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    match = re.search(r"\d+\.\d+\.\d+", proc.stdout + proc.stderr)
    return match.group(0) if match else ""


def install(root: Path, config: dict) -> None:
    arch = {"amd64": "x64", "x86_64": "x64", "arm64": "arm64", "aarch64": "arm64"}[platform.machine().lower()]
    target = platform.system().lower() + "-" + arch
    for name, spec in config["scanners"].items():
        try:
            current = find_binary(name, root, config)
        except ScannerError:
            current = ""
        if current and _installed_version(current) == spec["version"]:
            print(f"{name} {spec['version']}: уже установлен, {current}")
            continue
        asset = spec["assets"][target]
        with urllib.request.urlopen(spec["url"] + asset["file"], timeout=300) as resp:
            blob = resp.read()
        if hashlib.sha256(blob).hexdigest() != asset["sha256"]:
            raise ScannerError(f"{name}: SHA256 архива не совпал, установка отменена")
        exe = name + (".exe" if target.startswith("windows") else "")
        if asset["file"].endswith(".zip"):
            with zipfile.ZipFile(io.BytesIO(blob)) as arc:
                data = arc.read(exe)
        else:
            with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as arc:
                data = arc.extractfile(exe).read()
        dest = root / "tools" / exe
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        dest.chmod(0o755)
        print(f"{name} {spec['version']}: установлен, {dest}, SHA256 архива сверен")


if __name__ == "__main__":
    if sys.argv[1:] != ["install"]:
        raise SystemExit("использование: cred_scan_scanners.py install")
    install(Path(os.environ.get("PERPL_ROOT") or Path(__file__).resolve().parents[2]), load_config())
