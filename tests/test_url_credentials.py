"""Учётные данные внутри адреса: проверка отслеживаемых файлов репозитория.

Основание — разбор perpl-razbor-token-v-remote-url: форму «токен внутри адреса»
из двух сканеров ворот ловит только TruffleHog, gitleaks на подготовленном
образце молчит, а каталог .git ворота не сканируют вовсе. Поэтому нужна своя
проверка дерева: она краснеет на образцы в отслеживаемых файлах, а значения не
печатает — только файл, строку, вид находки, длину и отпечаток.
"""

import hashlib
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Образцы те же, что проверялись живым прогоном при разборе. Порядок важен:
# сначала адрес с учётными данными, потому что это и есть предмет проверки.
PATTERNS = (
    ("url_credentials", re.compile(rb"://[^\s/@:]{1,80}:[^\s/@]{8,}@[A-Za-z0-9.-]+")),
    ("github_fine_grained", re.compile(rb"github_pat_[A-Za-z0-9_]{20,}")),
    ("github_classic", re.compile(rb"ghp_[A-Za-z0-9]{20,}")),
    ("x_access_token_value", re.compile(rb"x-access-token:[A-Za-z0-9_]{8,}")),
)


def scan(data: bytes):
    """Возвращает находки видом (вид, смещение, длина, отпечаток) без значения."""
    found = []
    for kind, rx in PATTERNS:
        for match in rx.finditer(data):
            digest = hashlib.sha256(match.group(0)).hexdigest()[:16].upper()
            found.append((kind, match.start(), len(match.group(0)), digest))
    return found


def tracked_files():
    out = subprocess.run(
        ["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True
    )
    return [line for line in out.stdout.splitlines() if line]


class TestWorkingTree:
    def test_no_credentials_in_urls_in_tracked_files(self):
        hits = []
        for name in tracked_files():
            path = ROOT / name
            if not path.is_file():
                continue
            data = path.read_bytes()
            if b"\x00" in data:
                continue  # двоичный файл: адресов в нём не ищем
            for kind, offset, length, digest in scan(data):
                line = data.count(b"\n", 0, offset) + 1
                hits.append(f"{name}:{line} {kind} len={length} sha16={digest}")
        assert hits == [], "учётные данные в адресе в отслеживаемых файлах: " + "; ".join(hits)

    def test_scan_reaches_the_files_it_claims(self):
        names = tracked_files()
        assert len(names) > 300, f"под контролем версий всего {len(names)} файлов"
        assert "docs/perpl-fok-runbook.md" in names


class TestDetector:
    def test_catches_credentials_in_url(self):
        sample = ("https://" + "user" + ":" + "Abcdefgh12345" + "@" + "github.com/owner/repo")
        kinds = [k for k, _, _, _ in scan(sample.encode())]
        assert kinds == ["url_credentials"]

    def test_catches_github_token_forms(self):
        classic = ("ghp" + "_" + "A" * 36).encode()
        fine = ("github_pat" + "_" + "B" * 30).encode()
        assert [k for k, _, _, _ in scan(classic)] == ["github_classic"]
        assert [k for k, _, _, _ in scan(fine)] == ["github_fine_grained"]

    def test_catches_access_token_with_value(self):
        sample = ("x-access-token" + ":" + "Abcdefgh1234").encode()
        assert [k for k, _, _, _ in scan(sample)] == ["x_access_token_value"]

    def test_ignores_clean_urls_and_bare_prefixes(self):
        clean = "https://github.com/andykrivenko/perpl-onprem".encode()
        prose = ("имя пользователя остаётся x-access-token, префиксы ghp" + "_ и github_pat" + "_ проверяются").encode()
        assert scan(clean) == []
        assert scan(prose) == []

    def test_finding_does_not_expose_value(self):
        secret = "Abcdefgh" + "12345"
        sample = ("https://" + "user" + ":" + secret + "@" + "github.com/owner/repo").encode()
        (kind, offset, length, digest) = scan(sample)[0]
        assert kind == "url_credentials"
        assert offset == sample.index(b"://"), "смещение считается от начала файла"
        assert length > len(secret), "находка включает адрес, а не только значение"
        assert re.fullmatch(r"[0-9A-F]{16}", digest)
        assert secret not in str((kind, offset, length, digest))
