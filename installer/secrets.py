"""Separate protected local input for secrets (ngrok authtoken, MCP Bearer).

- Values are read with getpass (no echo, no shell history).
- Values are stored only via DPAPI (current-user scope) as binary blobs under
  state/secrets/<name>.bin; never written to logs, config files, or templates.
- Templates reference secrets BY NAME (env var / marker), never by value.
"""
from __future__ import annotations

import base64
import getpass
import hashlib
import os
import sys
from pathlib import Path

SECRET_NAMES = ("NGROK_AUTHTOKEN", "MCP_BEARER")

# Внутренние секреты, которые установщик создаёт сам: владельца не спрашиваем,
# значение нужно только службам на loopback. Отдельный список, а не расширение
# SECRET_NAMES: тот блок читается ручным вводом (getpass/форма владельца), и
# смешивание сломало бы его поток.
GENERATED_SECRET_NAMES = ("PREFECT_SERVER_API_AUTH_STRING",)

# Вторая строка авторизации Prefect, PREFECT_API_AUTH_STRING, здесь намеренно не
# значится: её значение обязано совпадать с серверной, поэтому установщик не
# генерирует её отдельно, а выводит из серверной (модуль 07-secrets.ps1). Отдельная
# генерация дала бы две разные строки и 401 на каждом клиентском вызове.

# Формат строки авторизации Prefect как на узле: ASCII, логин с двоеточием,
# длина 42 (6 знаков "admin:" и 36 знаков hex). Признаки проверки на узле
# (ASCII, двоеточие, длина) работают без новых исключений.
PREFECT_AUTH_LOGIN = "admin"
PREFECT_AUTH_LENGTH = 42


def generate_prefect_auth_string() -> str:
    """Строка авторизации Prefect: ASCII, двоеточие внутри, длина 42."""
    value = PREFECT_AUTH_LOGIN + ":" + os.urandom(18).hex()
    assert len(value) == PREFECT_AUTH_LENGTH
    return value


def ensure_generated_secret(store: "SecretStore", name: str) -> str:
    """Вернуть внутренний секрет, создав его только при отсутствии.

    Тихой ротации нет: существующее значение переиспользуется, иначе
    перезапуск установки менял бы авторизацию работающих служб.
    """
    if name not in GENERATED_SECRET_NAMES:
        raise ValueError(f"не генерируемый секрет: {name}")
    existing = store.load(name)
    if existing:
        return existing
    value = generate_prefect_auth_string()
    store.store(name, value)
    return value


def redact(_value: str) -> str:
    return "***"


class SecretStore:
    def store(self, name: str, value: str) -> None:  # pragma: no cover - abstract
        raise NotImplementedError

    def load(self, name: str) -> str | None:  # pragma: no cover - abstract
        raise NotImplementedError

    def exists(self, name: str) -> bool:  # pragma: no cover - abstract
        raise NotImplementedError


class MemorySecretStore(SecretStore):
    """Test double; never persisted."""

    def __init__(self) -> None:
        self._data: dict[str, str] = {}

    def store(self, name: str, value: str) -> None:
        self._data[name] = value

    def load(self, name: str) -> str | None:
        return self._data.get(name)

    def exists(self, name: str) -> bool:
        return name in self._data


class DpapiSecretStore(SecretStore):
    """Windows DPAPI (CryptProtectData / CryptUnprotectData), current-user scope.

    Blobs are stored under a directory only the owner account can read
    (ACL hardening is applied by the caller/installer).
    """

    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self.directory.mkdir(parents=True, exist_ok=True)

    def _path(self, name: str) -> Path:
        return self.directory / f"{name}.bin"

    def store(self, name: str, value: str) -> None:
        blob = _protect(value.encode("utf-8"))
        self._path(name).write_bytes(base64.b64encode(blob))

    def load(self, name: str) -> str | None:
        p = self._path(name)
        if not p.exists():
            return None
        try:
            blob = base64.b64decode(p.read_bytes())
            return _unprotect(blob).decode("utf-8")
        except Exception:
            return None

    def exists(self, name: str) -> bool:
        return self._path(name).exists()


def prompt_secret(label: str, confirm: bool = False) -> str:
    """Read a secret without echo and without shell history."""
    while True:
        value = getpass.getpass(f"{label}: ")
        if not value:
            print("(empty input, try again)")
            continue
        if confirm:
            again = getpass.getpass(f"{label} (repeat): ")
            if again != value:
                print("(mismatch, try again)")
                continue
        return value


def make_store(directory: Path, use_dpapi: bool) -> SecretStore:
    if use_dpapi and os.name == "nt":
        return DpapiSecretStore(directory)
    return MemorySecretStore()


# Куда установщик кладёт секреты узла: state\secrets под корнем установки.
# Значение по умолчанию совпадает с корнем из config\example.json, чтобы
# команда ввода работала на узле без лишних аргументов.
DEFAULT_SECRETS_DIR = r"C:\Perpl_onprem\state\secrets"


def dpapi_available() -> bool:
    """Хранилище узла пишется через DPAPI, поэтому только Windows."""
    return os.name == "nt"


def fingerprint(value: str) -> str:
    """Отпечаток значения: по нему сверяют запись, не показывая сам секрет."""
    return hashlib.sha256(value.encode("utf-8")).hexdigest().upper()


def main(argv: "list[str] | None" = None, store_factory=None) -> int:
    """Точка входа ручного ввода секрета: значение не печатается и не пишется в журнал.

    Решение владельца от 30.12.2026: у модуля появилась штатная команда ввода,
    потому что проверка перед установкой советовала внести секрет через этот
    файл, а входа не было. Запись идёт в хранилище узла тем же форматом, что
    читают модули установщика: base64 от DPAPI-блоба текущей учётки Windows.
    """
    import argparse

    parser = argparse.ArgumentParser(
        prog="secrets.py",
        description="Store an owner secret for the Perpl_onprem node in the node secret store.",
    )
    parser.add_argument("name", choices=list(SECRET_NAMES), help="secret name")
    parser.add_argument(
        "--dir",
        default=DEFAULT_SECRETS_DIR,
        help="secret store directory (default: %(default)s)",
    )
    parser.add_argument(
        "--no-confirm",
        action="store_true",
        help="ask for the value once instead of twice",
    )
    args = parser.parse_args(argv)

    if not dpapi_available():
        # DPAPI привязан к учётке Windows; на другой системе писать нечем и
        # молча подменять хранилище нельзя: установщик прочитает пустоту.
        print("secrets.py needs Windows DPAPI: the node secret store is written for the current Windows account", file=sys.stderr)
        return 3

    def default_store(directory: Path) -> SecretStore:
        return DpapiSecretStore(directory)

    build = store_factory or default_store
    store = build(Path(args.dir))
    value = prompt_secret(args.name, confirm=not args.no_confirm)
    store.store(args.name, value)
    print(f"stored: {args.name}, length {len(value)}, sha256 {fingerprint(value)}")
    return 0



# --------------------------------------------------------------------------- #
# Windows DPAPI (ctypes) — current-user scope
# --------------------------------------------------------------------------- #

def _protect(data: bytes) -> bytes:
    if os.name != "nt":
        raise OSError("DPAPI requires Windows")
    import ctypes
    from ctypes import wintypes

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD),
                    ("pbData", ctypes.POINTER(ctypes.c_char))]

    def _blob(b: bytes):
        buf = ctypes.create_string_buffer(b, len(b))
        return DATA_BLOB(len(b), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))

    def _read(blob) -> bytes:
        return ctypes.string_at(blob.pbData, blob.cbData)

    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    CRYPTPROTECT_UI_FORBIDDEN = 0x01
    inp = _blob(data)
    outp = DATA_BLOB()
    if not crypt32.CryptProtectData(
            ctypes.byref(inp), "perpl_onprem", None, None, None,
            CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(outp)):
        raise OSError("CryptProtectData failed")
    try:
        return _read(outp)
    finally:
        kernel32.LocalFree(outp.pbData)


def _unprotect(data: bytes) -> bytes:
    if os.name != "nt":
        raise OSError("DPAPI requires Windows")
    import ctypes
    from ctypes import wintypes

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD),
                    ("pbData", ctypes.POINTER(ctypes.c_char))]

    def _blob(b: bytes):
        buf = ctypes.create_string_buffer(b, len(b))
        return DATA_BLOB(len(b), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))

    def _read(blob) -> bytes:
        return ctypes.string_at(blob.pbData, blob.cbData)

    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    CRYPTPROTECT_UI_FORBIDDEN = 0x01
    inp = _blob(data)
    outp = DATA_BLOB()
    if not crypt32.CryptUnprotectData(
            ctypes.byref(inp), None, None, None, None,
            CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(outp)):
        raise OSError("CryptUnprotectData failed")
    try:
        return _read(outp)
    finally:
        kernel32.LocalFree(outp.pbData)


if __name__ == "__main__":
    raise SystemExit(main())
