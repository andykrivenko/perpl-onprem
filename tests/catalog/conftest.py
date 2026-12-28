"""Общие фикстуры гейта каталога.

Модули каталога нельзя импортировать все подряд: часть из них выполняет
действия прямо при импорте. Поэтому тест явно называет модуль, а сам модуль
получает временный корень вместо рабочего экземпляра.
"""
from __future__ import annotations

import http.server
import importlib.util
import os
import random
import string
import sys
import threading
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
LEVELS = {"unit", "integration", "quality"}

# DeepEval читает это при импорте: без телеметрии, .env и записи своих файлов.
os.environ.update(DEEPEVAL_TELEMETRY_OPT_OUT="1", DEEPEVAL_DISABLE_DOTENV="1",
                  DEEPEVAL_FILE_SYSTEM="READ_ONLY")
os.environ.pop("CONFIDENT_API_KEY", None)


def pytest_collection_modifyitems(items):
    bad = [i.nodeid for i in items if len(LEVELS & {m.name for m in i.iter_markers()}) != 1]
    if bad:
        raise pytest.UsageError("нужна ровно одна метка unit, integration или quality: " + ", ".join(bad))


@pytest.fixture
def repo_root() -> Path:
    return REPO


@pytest.fixture
def stack_root(tmp_path, monkeypatch) -> Path:
    """Пустой временный экземпляр стека; настоящие ключи из окружения убраны."""
    root = tmp_path / "stack"
    root.mkdir()
    monkeypatch.setenv("PERPL_ROOT", str(root))
    for name in ("GITHUB_REPO_TOKEN", "MCP_PROXY_AUTH_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    return root


@pytest.fixture
def load_module(stack_root, monkeypatch):
    """Загрузить catalog/<name>/<file> под отдельным именем."""
    def load(name: str, file: str = "flow.py"):
        path = REPO / "catalog" / name / file
        modname = "gate_" + name.replace("-", "_") + "_" + path.stem
        spec = importlib.util.spec_from_file_location(modname, path)
        module = importlib.util.module_from_spec(spec)
        monkeypatch.setitem(sys.modules, modname, module)
        monkeypatch.setattr(sys, "path", list(sys.path))
        spec.loader.exec_module(module)
        return module
    return load


@pytest.fixture
def call_flow():
    """Выполнить тело потока без сервера Prefect и без повторов."""
    from prefect.logging import disable_run_logger

    def call(flow, *args, **kwargs):
        with disable_run_logger():
            return flow.fn(*args, **kwargs)
    return call


@pytest.fixture
def http_status():
    """Локальный сервис, который на любой GET отвечает заданным кодом."""
    servers = []

    def start(code: int, headers: dict | None = None) -> str:
        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(code)
                for key, value in (headers or {}).items():
                    self.send_header(key, value)
                self.end_headers()
                self.wfile.write(b'{"login": "gate"}')

            def log_message(self, *args):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return f"http://127.0.0.1:{server.server_port}"

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


@pytest.fixture
def fake_github_token() -> str:
    """Выдуманный ключ правильной формы; собирается на лету, чтобы не лежать в репозитории."""
    rnd = random.Random(7)
    return "ghp_" + "".join(rnd.choices(string.ascii_letters + string.digits, k=36))
