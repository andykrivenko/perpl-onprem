"""Состав пакета FOK покрывает файлы, которые модули установщика требуют жёстко.

Живой дефект 30.12.2026, найденный архитектором: модуль 09-limit при первом
создании состояния кладёт baseline.json из config\\limit-params.example.json и
бросает исключение, если файла нет, а сборщик в описи пакета нёс из config только
schema.json и example.json. Чистая установка на FOK падала бы на этом шаге.
Тесты до правки были зелёными, потому что читали файл из репозитория, а не из
пакета.

Правило, которое держат эти проверки: файл, на который модуль установщика
ссылается как на приходящий в пакете, обязан быть в составе пакета сборщика.
Состав берётся из tools/build-fok-package.ps1: явные элементы $items, список
инструментов tools и связка ограничителя. Проверка статическая: она читает код
модулей и код сборщика, ничего не собирает.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILDER = ROOT / "tools" / "build-fok-package.ps1"
MODULES = ROOT / "installer" / "fok" / "modules"

# Каталоги, которые сборщик переносит целиком по индексу git.
WHOLESALE_PREFIXES = (
    "bin\\",
    "catalog\\",
    "requirements\\",
    "modules\\",
    "agentsecrets-svc\\",
    "as-server-src\\",
)

# Файлы, которые модули создают на узле сами, а не получают из пакета.
GENERATED_BY_MODULE = {
    "bin\\prefect-vault.cmd": "07-secrets.ps1 собирает обёртку из tools\\prefect-vault.cmd.template",
    "state\\perpl-profil-uzla.json": "13-profile.ps1 пишет профиль узла на узле",
}


def builder_text() -> str:
    return BUILDER.read_text(encoding="utf-8-sig")


def module_sources():
    return sorted(MODULES.glob("*.ps1"))


def package_paths_from_modules(prefix: str):
    """Пути вида <prefix>\\..., которые модули берут как файлы пакета."""
    pattern = re.compile(r"Join-Path \$(?:root|Root) '(" + prefix + r"\\[^']+)'", re.IGNORECASE)
    found = {}
    for src in module_sources():
        text = src.read_text(encoding="utf-8-sig")
        for match in pattern.finditer(text):
            found.setdefault(match.group(1), set()).add(src.name)
    return found


def covered_by_package(path: str, text: str) -> bool:
    if path.startswith(WHOLESALE_PREFIXES):
        return True
    if path in GENERATED_BY_MODULE:
        return True
    name = path.rsplit("\\", 1)[-1]
    return "'" + path + "'" in text or "'" + name + "'" in text


class TestModuleRequirements:
    def test_config_files_required_by_modules_are_in_package(self):
        text = builder_text()
        required = package_paths_from_modules("config")
        assert required, "модули обязаны ссылаться хотя бы на один файл конфигурации из пакета"
        missing = {p: sorted(who) for p, who in required.items() if not covered_by_package(p, text)}
        assert not missing, f"файл конфигурации требуется модулем, но не входит в пакет: {missing}"

    def test_limit_params_example_is_a_package_item(self):
        text = builder_text()
        assert "src = 'config\\limit-params.example.json'" in text, (
            "09-limit.ps1 требует config\\limit-params.example.json при первом создании baseline"
        )

    def test_tools_required_by_modules_are_in_package(self):
        text = builder_text()
        required = package_paths_from_modules("tools")
        assert required, "модули обязаны ссылаться хотя бы на один инструмент из пакета"
        missing = {p: sorted(who) for p, who in required.items() if not covered_by_package(p, text)}
        assert not missing, f"инструмент требуется модулем, но не входит в пакет: {missing}"

    def test_deployment_snapshot_tool_is_a_package_item(self):
        text = builder_text()
        assert "'prefect-deployments.py'" in text, (
            "08-prefect.ps1 требует tools\\prefect-deployments.py для сверки манифеста"
        )


class TestPackageCarriesClaims:
    """Фраза «The package carries <путь>» в модулях — обещание, которое проверяемо."""

    def test_every_claim_names_a_file_the_package_carries(self):
        text = builder_text()
        pattern = re.compile(r"The package carries ([A-Za-z0-9_.\\/:-]+)")
        claims = {}
        for src in module_sources():
            content = src.read_text(encoding="utf-8-sig")
            for match in pattern.finditer(content):
                claims.setdefault(match.group(1).rstrip(".,;"), set()).add(src.name)
        assert claims, "модули обязаны называть файлы, которые приходят в пакете"
        missing = {
            claim: sorted(who)
            for claim, who in claims.items()
            if ("\\" in claim or claim.endswith((".py", ".js"))) and not covered_by_package(claim, text)
        }
        assert not missing, f"модуль обещает файл в пакете, а сборщик его не кладёт: {missing}"


class TestLimiterBundle:
    def limiter_names(self) -> list:
        text = builder_text()
        match = re.search(r"\$limiterTools = @\(([^)]*)\)", text)
        assert match, "сборщик обязан объявлять связку ограничителя отдельным списком"
        return re.findall(r"'([^']+)'", match.group(1))

    def require_closure(self, start: Path) -> dict:
        seen, stack = {}, [start]
        while stack:
            current = stack.pop()
            if current in seen:
                continue
            assert current.exists(), f"модуль связки отсутствует в репозитории: {current}"
            content = current.read_text(encoding="utf-8")
            seen[current] = sorted(set(re.findall(r"require\('(\.[^']+)'\)", content)))
            for ref in seen[current]:
                nxt = (current.parent / ref).resolve()
                if nxt.suffix != ".js":
                    nxt = nxt.with_suffix(".js")
                stack.append(nxt)
        return seen

    def test_limiter_require_closure_is_listed(self):
        listed = set(self.limiter_names())
        closure = self.require_closure(ROOT / "tools" / "mcp-limit.js")
        names = {p.name for p in closure}
        missing = sorted(names - listed)
        assert not missing, f"модуль связки ограничителя требуется через require, но не в пакете: {missing}"

    def test_limiter_itself_is_listed(self):
        assert "mcp-limit.js" in self.limiter_names(), "09-limit.ps1 запускает tools\\mcp-limit.js из пакета"

    def test_no_extra_names_in_bundle(self):
        listed = set(self.limiter_names())
        names = {p.name for p in self.require_closure(ROOT / "tools" / "mcp-limit.js")}
        assert listed == names, f"список связки разошёлся с графом require: лишние {sorted(listed - names)}"


class TestGitFallback:
    """Сборка не должна падать только потому, что git нет в PATH дочернего процесса."""

    def test_git_is_resolved_before_use(self):
        text = builder_text()
        assert "Get-Command 'git'" in text, "сначала поиск git в PATH"
        assert "C:\\Perpl_onprem\\tools\\git\\cmd\\git.exe" in text, "запасной путь машины сборки"
        assert text.index("Get-Command 'git'") < text.index("C:\\Perpl_onprem\\tools\\git\\cmd\\git.exe")

    def test_invoke_uses_resolved_binary(self):
        text = builder_text()
        assert "& $gitExe -C $RepoRoot @GitArgs" in text, "вызов идёт через найденный бинарник"
        assert "& git -C $RepoRoot" not in text, "прямой вызов git из PATH оставил бы живой отказ"


def test_as_server_src_foreign_project_ids_are_not_packed():
    # Пункт «мелочи» P4E 30.12.2026: .agentsecrets/project.json и
    # .vercel/repo.json — чужие идентификаторы, в пакет они не едут.
    builder = BUILDER.read_text(encoding="utf-8-sig")
    lines = [ln for ln in builder.splitlines() if "-match" in ln and ".agentsecrets" in ln]
    assert len(lines) == 1
    assert ".vercel" in lines[0]
    assert "asSkipped" in lines[0] or "$asSkipped += $rel" in builder
