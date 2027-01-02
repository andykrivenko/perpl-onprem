"""Права служебной учётки на пути, которые она пишет, и корневая ошибка в хвосте.

Живой отказ окна 8r9 на FOK (02.01.2027): шаг 07 выполнил migrate от
администратора, Django при загрузке настроек создал
releases\\as-server-src\\agentsecrets-server-main\\logs\\django.log от
администратора, и служба AgentSecretsApi под pplx_svc не смогла в него писать:
PermissionError [Errno 13], шесть перезапусков nssm, /health молчал 120 с.
Здесь держится то, что нельзя проверить на Linux: порядок «право до первого
касания» и то, что хвост лога несёт корневую ошибку, а не только верхнюю.
"""

import pathlib
import subprocess
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
MODULES = ROOT / "installer" / "fok" / "modules"
SECRETS = MODULES / "07-secrets.ps1"


def _text(path: pathlib.Path) -> str:
    return path.read_text(encoding="utf-8-sig")


def _pwsh_path():
    import shutil

    found = shutil.which("pwsh")
    if found:
        return found
    alt = pathlib.Path("/tmp/pwsh/pwsh")
    return str(alt) if alt.exists() else None


def _run_ps(script: str) -> str:
    pwsh = _pwsh_path()
    if pwsh is None:
        import pytest

        pytest.skip("pwsh не найден: поведение хвоста живьём не проверяется")
    with tempfile.TemporaryDirectory() as td:
        path = pathlib.Path(td) / "proof.ps1"
        try:
            path.write_text(script, encoding="utf-8")
            out = subprocess.run(
                [pwsh, "-NoProfile", "-NonInteractive", "-File", str(path)],
                capture_output=True,
                text=True,
                timeout=180,
            )
        finally:
            if path.exists():
                path.unlink()
    return (out.stdout or "") + (out.stderr or "")


def _function_block(text: str, name: str) -> str:
    start = text.index("function " + name)
    brace = text.index("{", start)
    depth = 0
    for index in range(brace, len(text)):
        if text[index] == "{":
            depth += 1
        elif text[index] == "}":
            depth -= 1
            if depth == 0:
                return text[start : index + 1]
    raise AssertionError("не найдено конца функции " + name)


def test_the_api_log_directory_gets_the_service_right_before_migrate():
    t = _text(SECRETS)
    # Django создаёт logs\ и RotatingFileHandler при загрузке настроек, значит
    # первым файл создаёт тот, кто первым запускает manage.py: здесь это
    # установщик от администратора. Право на каталог выдаётся до этого запуска.
    grant_at = t.index("$apiLogRight = Grant-PerplAclSid -Path $apiLogDir")
    migrate_at = t.index("$migrate = Invoke-PerplProcess")
    assert grant_at < migrate_at, "право на каталог логов обязано стоять до migrate"
    assert "$apiLogDir = Join-Path $apiSrc 'logs'" in t, "каталог логов берётся из дерева исходников Api"
    assert "-Account $apiLogAccount -Rights 'Modify'" in t
    # Наследование вниз и SID, а не имя: проверяет помощник common.psm1, он же
    # регистрирует откат и делает контрольное чтение ACL.
    assert "New-Item -ItemType Directory -Path $apiLogDir -Force" in t
    assert t.index("New-Item -ItemType Directory -Path $apiLogDir") < grant_at


def test_the_granted_api_log_account_is_the_service_account_and_not_empty():
    t = _text(SECRETS)
    assert "$apiLogAccount = [string]$svc['AgentSecretsApi'].account" in t
    # Пустая учётка — отказ, а не молчаливая выдача прав неизвестно кому.
    assert "[string]::IsNullOrWhiteSpace($apiLogAccount)" in t
    assert "installer config has no account for AgentSecretsApi" in t


def test_migrate_stays_under_the_installer_with_its_secret_in_the_child_environment():
    # Выбор механизма: право на каталог, а не одноразовая задача от служебной
    # учётки. Пароль базы едет только окружением дочернего процесса, а задача
    # планировщика положила бы его в описание задачи или в файл-обёртку.
    t = _text(SECRETS)
    assert "'POSTGRES_PASSWORD' = $dbPassword" in t
    assert "Invoke-PerplProcess -FilePath $apiPy -Arguments $migrateArgs" in t
    assert "$migrateArgs = '\"' + $managePy + '\" migrate --noinput'" in t
    assert "Register-ScheduledTask" not in t, "migrate не переносится в задачу планировщика"


def test_the_log_directory_of_every_nssm_service_is_opened_to_its_account():
    # Тот же класс в шагах 08 и 09: каталог logs\ создаёт установщик от
    # администратора, а nssm открывает в нём свои файлы от имени службы.
    cases = {
        "08-prefect.ps1": "Install-PerplCmdService -NssmPath",
        "09-engine.ps1": "Install-PerplCmdService -NssmPath",
        "09-bridge.ps1": "Install-PerplCmdService -NssmPath",
        "09-limit.ps1": "Install-PerplNssmService -NssmPath",
    }
    for name, install_call in cases.items():
        t = _text(MODULES / name)
        grant = "Grant-PerplAclSid -Path $logDir -Account $acct -Rights 'Modify'"
        assert grant in t, name + ": права на каталог логов службы не выдаются"
        assert t.index(grant) < t.index(install_call), name + ": право обязано стоять до создания службы"
        # Системной учётке право не нужно: она покрыта наследованием диска.
        assert "@('LocalSystem', 'SYSTEM', 'NT AUTHORITY\\SYSTEM') -notcontains $acct" in t, name


def test_the_log_tail_carries_the_root_exception_of_a_chained_traceback():
    # Живой отказ 02.01.2027: в stderr лежала цепочка, где первым напечатано
    # PermissionError (причина), а последним ValueError про обработчик файла.
    # Хвост в 20 строк оставлял только верхнюю ошибку, и причина отказа
    # терялась. Проверка живая: функции берутся из модуля и запускаются.
    t = _text(SECRETS)
    hide = _function_block(t, "Hide-PerplSecretValues")
    tail = _function_block(t, "Get-PerplReadinessLogTail")
    script = hide + "\n\n" + tail + r"""

$tmp = Join-Path ([System.IO.Path]::GetTempPath()) ('d93-' + [guid]::NewGuid().ToString('N') + '.log')
$lines = @('Traceback (most recent call last):')
for ($i = 1; $i -le 40; $i++) { $lines += ('  File "server.py", line ' + $i + ', in boot') }
$lines += "PermissionError: [Errno 13] Permission denied: 'django.log'"
$lines += 'The above exception was the direct cause of the following exception:'
$lines += 'Traceback (most recent call last):'
for ($i = 1; $i -le 30; $i++) { $lines += ('  File "config.py", line ' + $i + ', in configure') }
$lines += "ValueError: Unable to configure handler 'file'"
Set-Content -LiteralPath $tmp -Value $lines -Encoding utf8
$out = Get-PerplReadinessLogTail -ServiceName 'AgentSecretsApi' -Logs @{ 'AgentSecretsApi' = @{ stdout = ''; stderr = $tmp } } -Lines 20
Remove-Item -LiteralPath $tmp -Force
if ($out -match 'root exception: PermissionError') { 'ROOT-PRESENT' } else { 'ROOT-ABSENT' }
if ($out -match 'ValueError') { 'TOP-PRESENT' } else { 'TOP-ABSENT' }
"""
    out = _run_ps(script)
    assert "ROOT-PRESENT" in out, "хвост обязан нести корневую ошибку цепочки: " + out[-400:]
    assert "TOP-PRESENT" in out, "верхняя ошибка из хвоста не пропадает: " + out[-400:]


def test_the_root_exception_is_not_duplicated_when_the_tail_already_has_it():
    t = _text(SECRETS)
    assert "$text.Contains($maskedRoot)" in t, "повтор строки, уже стоящей в хвосте, не добавляется"
