"""Порядок предоконной проверки на FOK: чтение отчёта после установки и снятие заданием.

Раздел 3.6 и приложение А документа окна. FOK — тестовая копия и место
развёртывания одновременно (решение владельца 31.12.2026). Задача 1.5.29:
установка идёт только заданием perpl-window-install, снятие — только заданием
perpl-window-uninstall, а команды проверки читают результат из журнала окна и
отчёта приёмки. Прямой вызов загрузчика и прямой вызов скрипта снятия из сессии
запрещены, поэтому А.11.1 не устанавливает, а читает, и А.11.2 не снимает сама.

Метка запуска: отчёт приёмки обязан принадлежать именно этому запуску установки.
Границы запуска берутся из журнала окна — строки install: starting as и
install: bootstrap exit=<код>, между ними лежит время сборки отчёта.

На FOK шесть заданий окна уже стоят после А.9, поэтому подмена регистрации в
А.11.2 не срабатывает ни разу: она остаётся страховкой для гипотетической
true-копии, где канала WinRM нет. Порядок её шагов и есть предмет проверки:
перестановка делает шаг бессмысленным — карта до снятия пуста либо подмена
переживает прогон как след, которого окно не знает.

Проверки текстовые: они читают документ и не исполняют PowerShell.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs" / "perpl-okno-zhivogo-progona-fok.md"
SECTION_FIRST = "### А.11.1 perpl-window-precheck.ps1"
SECTION_SECOND = "### А.11.2 perpl-window-precheck-uninstall.ps1"
FENCE = "```powershell"
NAMES = (
    "perpl-window-tunnel",
    "perpl-window-move",
    "perpl-window-install",
    "perpl-window-restore",
    "perpl-window-uninstall",
    "perpl-window-account-probe",
)


def section_block(section: str) -> str:
    """Текст скрипта из раздела приложения А: единственный блок powershell раздела."""
    text = DOC.read_text(encoding="utf-8")
    assert section in text, f"в документе окна нет раздела {section}"
    start = text.index(section)
    fence = text.index(FENCE, start)
    end = text.index("```", fence + len(FENCE))
    block = text[fence + len(FENCE):end]
    assert block.strip(), f"блок {section} пуст"
    return block


def first_block() -> str:
    return section_block(SECTION_FIRST)


def second_block() -> str:
    return section_block(SECTION_SECOND)


def test_the_first_command_defines_its_own_paths() -> None:
    block = first_block()
    for line in (
        "$ErrorActionPreference = 'Stop'",
        "[ValidateSet('first', 'second')][string]$Phase = 'first'",
        "$report = Join-Path $Root 'state\\\\install\\\\fok-acceptance-8.2.json'",
        "$logPath = Join-Path $LogDir ('precheck-' + $Phase + '",
    ):
        assert block.count(line) == 1, (
            "первая команда обязана определять свои пути ровно один раз: "
            + line
            + " — при разделении скрипта определения теряются"
        )


def test_the_first_command_reads_the_report_and_never_installs() -> None:
    block = first_block()
    assert "PRECHECK PASS" in block, (
        "первая команда обязана заканчиваться строкой PRECHECK PASS: на ней стоит точка приёмки для аудитора"
    )
    assert "owner_vault_login_absent" in block, (
        "первая команда обязана называть причину единственного красного критерия"
    )
    for forbidden in (
        "Start-Process",
        "run-bootstrap.cmd",
        "Start-ScheduledTask",
        "Invoke-Loader",
        "Read-Host",
    ):
        assert forbidden not in block, (
            "установка идёт только заданием perpl-window-install: в команде чтения отчёта не должно быть "
            + forbidden
        )


def test_the_first_command_binds_the_report_to_its_own_run() -> None:
    block = first_block()
    assert "install: starting as" in block, (
        "метка запуска берётся из журнала окна: строка начала работы задания установки"
    )
    assert "install: bootstrap exit=" in block, (
        "метка запуска требует и строку кода выхода задания установки"
    )
    assert "RoundtripKind" in block and "ToLocalTime()" in block, (
        "время отчёта в UTC обязано приводиться к местному времени журнала, иначе границы запуска несравнимы"
    )
    assert "the report is not from this run" in block, (
        "отчёт чужого запуска обязан отвергаться отдельной причиной отказа"
    )


def test_the_second_command_carries_all_three_phases() -> None:
    block = second_block()
    for marker in (
        "PRECHECK MAP PASS",
        "PRECHECK REMOVAL PASS",
        "PRECHECK UNINSTALL PASS",
    ):
        assert marker in block, f"вторая команда обязана иметь свою итоговую строку: {marker}"
    assert "[ValidateSet('map', 'removal', 'verify')][string]$Phase = 'map'" in block, (
        "фазы снятия обязаны быть отдельными командами: снимок до, снятие, сверка после"
    )


def test_the_removal_goes_by_the_window_task() -> None:
    block = second_block()
    assert "Start-ScheduledTask -TaskName $UninstallTask" in block, (
        "снятие обязано идти заданием perpl-window-uninstall, а не прямым вызовом из сессии"
    )
    assert "uninstall-fok.ps1" not in block, (
        "прямого вызова скрипта снятия из сессии быть не должно: канал ремонтирует задание"
    )
    assert "uninstall: exit=" in block, (
        "код снятия читается из журнала окна: задание не возвращает код команде запуска"
    )


def test_the_map_is_taken_before_the_removal_and_compared_after_it() -> None:
    block = second_block()
    register = block.index("Register-ScheduledTask")
    map_file = block.index("Set-Content -LiteralPath $MapPath")
    map_call = block.index("$map = Get-WindowTaskMap")
    start = block.index("Start-ScheduledTask -TaskName $UninstallTask")
    compare = block.index("the removal touched the window task")
    assert register < map_call, (
        "карта до снятия снимается после регистрации подмены, а не до неё"
    )
    assert map_file < start, (
        "файл карты заданий пишется до запуска задания снятия: иначе сверять будет не с чем"
    )
    assert start < compare, (
        "сверка карты идёт после снятия, а не до него"
    )


def test_the_substitute_is_removed_only_after_the_integrity_check() -> None:
    block = second_block()
    compare = block.index("the removal touched the window task")
    unregister = block.index("Unregister-ScheduledTask")
    assert compare < unregister, (
        "подмена снимается после сверки карты: до сверки она доказательство шага"
    )


def test_the_substitute_is_only_a_stand_in_for_a_missing_task() -> None:
    block = second_block()
    guard = (
        "if (Get-ScheduledTask -TaskName $n -ErrorAction SilentlyContinue) { continue }"
    )
    assert guard in block, (
        "задание, которое уже стоит, скрипт обязан оставить как есть: подмена только для отсутствующего"
    )
    for name in NAMES:
        assert f"'{name}'" in block, f"в списке заданий окна нет имени {name}"


def test_the_substitute_uses_a_harmless_action() -> None:
    block = second_block()
    assert "-Execute 'cmd.exe' -Argument '/c exit 0'" in block, (
        "подмена обязана быть безвредной: cmd.exe /c exit 0"
    )


def test_the_journals_of_the_commands_go_to_the_window_directory() -> None:
    for block in (first_block(), second_block()):
        assert "'C:\\\\ngrok-window'" in block, (
            "журналы команд пишутся в C:\\ngrok-window: снятие удаляет state\\install, "
            "и открытый файл там блокировал бы удаление"
        )
        assert "state\\\\install\\\\precheck" not in block, (
            "журнал команды в state\\install оставил бы остаток: этот каталог снятие удаляет"
        )


def test_both_blocks_are_pure_ascii() -> None:
    for block in (first_block(), second_block()):
        bad = sorted({ch for ch in block if ord(ch) > 127})
        assert not bad, f"в текстах приложения А не-ASCII символы {bad}: сухой прогон пишет блок как ASCII"


def test_the_window_section_runs_on_fok_by_window_tasks() -> None:
    text = DOC.read_text(encoding="utf-8")
    heading = "### 3.6 Предоконная проверка на FOK: чтение отчёта после установки и снятие заданием"
    assert heading in text, (
        "раздел 3.6 обязан называть FOK, чтение отчёта и снятие заданием: отдельной копии узла нет"
    )
    for old in (
        "### 3.6 Предоконная проверка на копии одной командой",
        "### 3.6 Предоконная проверка на FOK двумя командами",
    ):
        assert old not in text, f"прежнее название раздела обязано уйти: {old}"
    start = text.index(heading)
    end = text.index("## 4. Шаг 1.", start)
    section = text[start:end]
    assert "Закрытые вопросы" in section, (
        "закрытые вопросы обязаны стоять в разделе предоконной проверки"
    )
    assert section.count("Решение владельца 31.12.2026") >= 5, (
        "решения владельца обязаны быть помечены в разделе"
    )
    assert "Решение архитектора 31.12.2026 по коду снятия" in section, (
        "число входов владельца — следствие кода снятия, и решение обязано быть помечено архитектором, "
        "а не владельцем"
    )
    for marker in (
        "PRECHECK PASS",
        "PRECHECK UNINSTALL PASS",
        "зарезервированным адресом FOK",
        "вход владельца в хранилище",
        "Start-ScheduledTask -TaskName perpl-window-install",
        "pre-install-baseline",
        "-Phase first",
        "-Phase verify",
    ):
        assert marker in section, f"в разделе 3.6 нет обязательного элемента: {marker}"


def test_the_precheck_has_no_interactive_prompt() -> None:
    text = DOC.read_text(encoding="utf-8")
    start = text.index("### 3.6 ")
    end = text.index("## 4. Шаг 1.", start)
    section = text[start:end]
    assert "Read-Host" not in section, (
        "интерактивного вопроса в проверке нет: вход владельца координирует исполнитель окна"
    )
    for block in (first_block(), second_block()):
        assert "Read-Host" not in block, (
            "скрипты проверки не спрашивают ничего и не ждут нажатия Enter"
        )


def test_the_first_command_accepts_only_the_measured_vault_causes() -> None:
    block = first_block()
    for cause in (
        "owner_vault_login_absent",
        "no active project",
        "keychain-auth daemon did not match the installed binary",
    ):
        assert cause in block, (
            "в перечне причин красного W82-11 нет замера: " + cause
        )
    assert "$vaultCauses = @(" in block, (
        "причины обязаны быть перечнем, а не одиночной проверкой: замер дал два исхода"
    )
    assert "if ($cause -eq '')" in block, (
        "причина вне перечня обязана останавливать команду, а не продолжаться"
    )
    text = DOC.read_text(encoding="utf-8")
    start = text.index(SECTION_FIRST)
    end = text.index(SECTION_SECOND, start)
    prose = text[start:end]
    assert "оба означают одно" in prose, (
        "в тексте обязано быть сказано, что оба исхода замера означают одно: вход владельца не сделан"
    )
    assert "остановка, а не продолжение" in prose, (
        "причина вне перечня и ноль красных обязаны быть остановкой по тексту"
    )


def test_the_missing_batch_logon_right_is_a_provisioning_fault() -> None:
    prose = section_between(SECTION_FIRST, SECTION_SECOND)
    assert "Рядом с этим перечнем стоит отказ подготовки" in prose, (
        "отказ подготовки обязан стоять рядом с перечнем причин А.11.1, иначе первый случай прочтут как обычный красный"
    )
    assert "provisioning fault" in prose, (
        "отказ подготовки обязан быть назван тем же текстом, что даёт код приёмки"
    )
    assert "91-acceptance-82.ps1" in prose and "строка 155" in prose, (
        "место отказа обязано быть указано файлом и строкой, иначе формулировку не сверить с кодом"
    )
    assert "SeBatchLogonRight" in prose, (
        "причина отказа подготовки обязана быть названа: отсутствие права SeBatchLogonRight у учётной записи пробы"
    )
    assert "не красный критерий W82-11" in prose, (
        "отказ подготовки обязан быть отделён от красного критерия W82-11"
    )
    assert "не повод зачитать окно с кодом 3" in prose, (
        "отказ подготовки не даёт права зачесть окно с кодом 3"
    )
    assert "отказ подготовки, который разбирается до зачёта прогона" in prose, (
        "порядок обязан быть назван: отказ подготовки разбирается до зачёта прогона"
    )


def section_between(start_marker: str, end_marker: str) -> str:
    """Кусок документа между двумя маркерами: заголовок начала входит, конец нет."""
    text = DOC.read_text(encoding="utf-8")
    assert start_marker in text, f"в документе нет раздела {start_marker}"
    start = text.index(start_marker)
    end = text.index(end_marker, start)
    return text[start:end]


def account_probe_block() -> str:
    return section_block("### А.7 perpl-window-account-probe.ps1")


def test_the_account_probe_uses_the_scheduled_task_mechanism() -> None:
    block = account_probe_block()
    assert "System.Diagnostics.ProcessStartInfo" not in block, (
        "запуск с явными учётными данными из задания в session 0 падает 0xC0000142: "
        "проба обязана идти разовым заданием планировщика"
    )
    for marker in (
        "SeBatchLogonRight",
        "Register-ScheduledTask",
        "-Password $plain",
        "Start-ScheduledTask",
        "Unregister-ScheduledTask",
        "ACCOUNT_PROBE ok",
    ):
        assert marker in block, (
            "в пробе учётки нет обязательного элемента механизма: " + marker
        )


def test_the_batch_logon_right_is_decided_by_a_control_export() -> None:
    block = account_probe_block()
    assert "secedit" in block and "/configure" in block, (
        "право выдаётся рецептом secedit: export, правка, configure"
    )
    assert "policy control export produced no file" in block, (
        "результат решает контрольная выгрузка: без неё исход права недоказуем"
    )
    assert "SeBatchLogonRight was not applied for" in block, (
        "несовпадение контрольной выгрузки после выдачи обязано быть отказом"
    )
    assert "SeBatchLogonRight is still present for" in block, (
        "несовпадение контрольной выгрузки после снятия обязано быть отказом"
    )
    assert "$granted -and $sid" in block, (
        "снимается только своя выдача: право снимается лишь тогда, когда его выдала эта проба"
    )


def test_the_account_probe_never_redirects_and_never_prints_the_password() -> None:
    block = account_probe_block()
    assert "RedirectStandardOutput" not in block, (
        "перенаправление вывода делает обёртка cmd, а не сама проба"
    )
    assert "/c whoami > \"" in block, (
        "вывод whoami обязан уходить в файл перенаправлением в аргументе задания"
    )
    assert "-Password $plain" in block, (
        "пароль уходит параметром Register-ScheduledTask"
    )
    assert "$plain = $null" in block, (
        "после регистрации задания открытый пароль обнуляется"
    )


def test_the_account_probe_task_carries_the_proven_form() -> None:
    block = account_probe_block()
    assert "run.cmd" not in block, (
        "файл-обёртка выбрасывается целиком: матрица 31.12.2026 показала его нестабильность"
    )
    assert "$argument = '/c whoami > \"" in block, (
        "перенаправление стоит прямо в аргументе cmd.exe, как в доказанной живьём форме L1"
    )
    assert (
        "New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries "
        "-ExecutionTimeLimit (New-TimeSpan -Minutes 5)" in block
    ), "набор параметров задания L1 назван явно тремя значениями"
    assert "-Settings $l1Settings" in block, (
        "набор параметров L1 обязан уходить в регистрацию задания"
    )
    assert "-RunLevel" not in block, "уровень запуска в форме L1 не задаётся"
    action = [ln for ln in block.splitlines() if "New-ScheduledTaskAction" in ln]
    assert len(action) == 1, action
    assert "-WorkingDirectory" not in action[0], (
        "рабочий каталог действия в форме L1 не задаётся"
    )


def test_the_account_probe_block_is_pure_ascii() -> None:
    block = account_probe_block()
    block.encode("ascii")


def matrix_rows(section: str) -> dict:
    """Строки матрицы проб: ячейки, где 0 проба, 1 программа, 2 учётка, 3 redirect, 4 станция, 5 исход."""
    rows = {}
    for line in section.splitlines():
        if not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) != 6:
            continue
        name = cells[0]
        if not name or set(name) <= {"-", " "} or name == "Проба":
            continue
        rows[name] = cells
    return rows


def assert_probe_subjects(section: str) -> None:
    """Предмет каждой пробы проверяется по её собственной строке, а не по тексту раздела."""
    rows = matrix_rows(section)
    expected = {"A", "B", "E1", "E2.1", "E2.2", "E2.3", "E3"}
    assert set(rows) == expected, (
        "матрица обязана содержать ровно семь строк проб, найдено: " + ", ".join(sorted(rows))
    )
    assert "perpl_probe" in rows["A"][2], "в строке A потерян предмет: учётка perpl_probe"
    assert rows["A"][3] == "да", "в строке A потерян предмет: redirect да"
    assert "LoadUserProfile" in rows["B"][4], (
        "в строке B потерян предмет: LoadUserProfile и созданный профиль"
    )
    assert "администратор" in rows["E1"][2], (
        "в строке E1 потерян предмет: свежий локальный администратор"
    )
    assert "System32" in rows["E1"][1], "в строке E1 потерян предмет: cmd.exe из System32"
    assert "267011" in rows["E2.1"][5] or "0x80070569" in rows["E2.1"][5], (
        "в строке E2.1 потерян предмет: код 267011 и причина 0x80070569"
    )
    assert "S4U" in rows["E2.2"][4], "в строке E2.2 потерян предмет: S4U-регистрация"
    assert rows["E2.3"][3] == "нет", "в строке E2.3 потерян предмет: redirect нет"
    assert "вывод файлом" in rows["E2.3"][1], (
        "в строке E2.3 потерян предмет: вывод файлом через обёртку cmd"
    )
    assert "Register-ScheduledTask" in rows["E2.3"][2], (
        "в строке E2.3 потерян предмет: пароль в Register-ScheduledTask"
    )
    assert "SeBatchLogonRight" in rows["E2.3"][4], (
        "в строке E2.3 потерян предмет: право SeBatchLogonRight"
    )
    assert "Service-0x0-2b648b7$" in rows["E3"][4], (
        "в строке E3 потерян предмет: станция Service-0x0-2b648b7$"
    )


def test_the_defect_matrix_names_every_probe_with_its_subject() -> None:
    section = section_between("### 2.8 ", "## 3. Общие правила окна")
    header = "| Проба | Программа | Учётка | Redirect | Станция и контекст запуска | Исход |"
    assert header in section, (
        "у каждой пробы обязан быть предмет: программа, учётка, redirect, станция и контекст, исход"
    )
    for probe in ("| A |", "| B |", "| E1 |", "| E2.1 |", "| E2.2 |", "| E2.3 |", "| E3 |"):
        assert probe in section, f"в матрице проб нет строки {probe}"
    for marker in (
        "0xC0000142",
        "-1073741502",
        "STATUS_DLL_INIT_FAILED",
        "CreateProcessWithLogonW",
        "0x80070569",
        "ERROR_LOGON_TYPE_NOT_GRANTED",
        "267011",
        "LoadUserProfile",
        "Service-0x0-2b648b7$",
        "SharedSection=1024,20480,768",
        "Отказано в доступе",
    ):
        assert marker in section, f"в записи дефекта нет замера: {marker}"
    assert "ложное зелёное" in section, (
        "проба обязана быть названа неэквивалентной приёмке: иначе её успех читается как зелёный"
    )
    assert "python.exe" in section and "perpl_svc" in section, (
        "предмет приёмки назван явно: python из окружения Prefect под perpl_svc"
    )
    assert_probe_subjects(section)


def test_the_green_label_alone_is_not_proof() -> None:
    probe = section_between("### А.7 perpl-window-account-probe.ps1", "### А.8 ")
    assert "Что считается зелёным" in probe, (
        "рядом со слотом L1 обязано стоять требование о том, что считается зелёным"
    )
    assert "Печатная метка `GREEN` доказательством не является" in probe, (
        "печатная метка GREEN не является доказательством"
    )
    assert "код возврата задания" in probe, (
        "доказательство — код возврата задания"
    )
    assert "файла вывода с ожидаемым содержимым" in probe, (
        "доказательство — наличие файла вывода с ожидаемым содержимым"
    )
    assert "разобранные строки" in probe, (
        "доказательство — разобранные строки, а не слово в выводе"
    )
    assert "`AS_ENV` с `ok=True`" in probe, (
        "для W82-11 доказательство названо по строке AS_ENV с ok=True"
    )
    assert "`vault:true` больше нуля" in probe, (
        "для W82-11 доказательство названо по счётчику vault:true больше нуля"
    )
    assert "только расчёт по числам" in probe, (
        "зелёным считается только расчёт по числам"
    )
    assert "`Say` в конвейере" in probe and "1.5.23" in probe, (
        "основание требования — ложная метка GREEN из-за Say в конвейере, класс 1.5.23"
    )
    assert "Успех считается по факту, а не по печатной метке" in probe, (
        "формулировка успеха пробы считается по факту, а не по печатной метке"
    )
    assert "`$taskCode -eq 0`" in probe and "`whoami.out`" in probe, (
        "успех пробы — код возврата задания 0 и файл вывода whoami.out"
    )
    assert "`ACCOUNT_PROBE ok` печатается только после неё" in probe, (
        "строка ACCOUNT_PROBE ok печатается только после проверки кода и файла"
    )


def test_the_precheck_is_named_an_appendix_script() -> None:
    section = section_between("### 3.6 ", "## 4. Шаг 1.")
    assert "tests/test_window_precheck_doc.py" in section, (
        "рядом с PRECHECK обязан быть назван тест, который его проверяет"
    )
    assert "проверяет присутствие текста, а не поведение" in section, (
        "PRECHECK называется тем, чем он является: текстом приложения, а не кодом установщика"
    )
    assert "только после его живого прогона в окне" in section, (
        "опора на PRECHECK как на предохранитель допускается только после живого прогона"
    )
    assert "остановка по живому прогону PRECHECK при причине вне перечня" in section, (
        "остановка формулируется как исход живого прогона, а не как свойство кода"
    )
    assert "а не как свойство кода установщика" in section, (
        "формулировка обязана отделять документ от кода установщика"
    )
    for cause in (
        "owner_vault_login_absent",
        "no active project",
        "keychain-auth daemon did not match the installed binary",
    ):
        assert cause in section, f"перечень замеренных причин неполон: {cause}"


def test_the_window_rule_has_two_lessons() -> None:
    section = section_between("### 3.7 ", "## 4. Шаг 1.")
    assert "1. Предоконная проба совпадает с проверяемым предметом по механизму" in section, (
        "первый урок: проба совпадает с предметом по механизму, а на чистом узле проверяет только механизм"
    )
    assert "предмет доказывается эталоном и приёмкой" in section, (
        "первый урок обязан назвать, чем доказывается предмет"
    )
    assert (
        "2. Предусловие окна либо подтверждено записью до открытия, либо окно не открывается"
        in section
    ), "второй урок: неподтверждённое до открытия предусловие не открывает окно"


def test_the_probe_prerequisite_is_a_closing_requirement() -> None:
    section = section_between("## 9. Критерии готовности окна целиком", "## 10. Откат")
    assert "получена до окна" not in section, (
        "критерий больше не утверждает, что проба получена до окна: это факт, а не порядок"
    )
    assert "к моменту закрытия окна" in section, (
        "критерий требует записи фактического исхода к моменту закрытия окна"
    )
    assert "отклонением перечня" in section, (
        "подтверждение внутри окна обязано отсылать к перечню отклонений"
    )


def test_the_fifth_deviation_is_recorded_retroactively() -> None:
    section = section_between("### 11.2. Перечень отклонений окна", "## 12. История")
    assert "5. Предусловие 3.3" in section, (
        "пятое отклонение — предусловие 3.3, подтверждённое внутри окна"
    )
    assert "11:40" in section and "10:59" in section, (
        "в записи обязаны быть оба времени: подтверждения и открытия окна"
    )
    assert "задним числом" in section, (
        "запись сделана задним числом и обязана быть помечена"
    )
    assert "до переезда канала и установки" in section, (
        "в записи сказано, что ворота сработали до переезда канала и установки"
    )


def test_both_slots_are_marked_before_the_merge() -> None:
    package = section_between("### 2.1 Пакет и лок", "### 2.2 Загрузчик")
    assert "Слот до слияния, незаполненный: числа пакета П50" not in package, (
        "слот П50 заполнен числами пересборки, пометки о незаполненности быть не должно"
    )
    assert "Слот П50 заполнен по описи нового пакета" in package, (
        "слот чисел П50 и отпечатка нового uninstall-fok.ps1 обязан нести числа пересборки"
    )
    for fact in (
        "fok-installer-20270101011154.zip",
        "20586578",
        "E5E60084AFDB047F4792CAE833BD363D99E30264D7D566C710AA14020E1B7788",
        "37aefe20c15004fc640e807e7fc9c0a902b6b926",
        "2026-12-31T22:12:29Z",
        "31138 байт",
        "247C9B8F125F6D419BB0C66682A9923780C182EE0BF31AB9AFA94F1525E967F1",
    ):
        assert fact in package, "в слоте П50 потерян факт пересборки: " + fact
    assert "слияние этой ветки держит только слово владельца" in package, (
        "заполненный слот не держит слияние, его держит только слово владельца"
    )
    probe = section_between("### А.7 perpl-window-account-probe.ps1", "### А.8 ")
    assert "Слот L1, незаполненный до слияния" not in probe, (
        "слот строки пробы L1 на laptop_2 заполнен, пометки о незаполненности быть не должно"
    )
    assert "Эталон предмета, laptop_2, 31.12.2026, проба L1" in probe, (
        "слот L1 обязан нести строку эталона предмета с laptop_2"
    )
    for fact in (
        "241664 байт",
        "1814FA4ED30F08B7D93D2E0E649BAAECBC87D3DE9AB03B67E707A5EA164C9947",
        "267011",
        "0x80070569",
        "«W82SIM ok»",
        "8565BA08F158A2A15072B9B83049D62A64CBCC05E5A335CDDE3202E2689C5D3F",
        "4216 байт",
        "A4ABF8189598BAF19D99B48C17B1AF769F5164A751005A7EF51ED66383ACF781",
        "ReadAndExecute",
        "событий 104/101",
    ):
        assert fact in probe, "в строке эталона L1 потерян факт: " + fact


def test_probe_work_directory_is_outside_profiles_with_rights_on_the_whole_path() -> None:
    """Рабочий каталог пробы не берётся из TEMP вызывающего: у задания своя учётка, и
    прохода по чужому профилю у неё нет (живой FOK 31.12.2026, событие 201/0x8007010B)."""
    probe = section_between("### А.7 perpl-window-account-probe.ps1", "### А.8 ")
    assert "$workRoot = 'C:\\ngrok-window\\probe'" in probe, (
        "рабочий каталог пробы не берётся из TEMP вызывающего: это чужой профиль"
    )
    assert "$work = Join-Path $workRoot ('perpl-account-probe-'" in probe
    assert "$work = Join-Path $env:TEMP" not in probe, (
        "рабочий каталог пробы не берётся из TEMP вызывающего: это чужой профиль"
    )
    assert "foreach ($p in @('C:\\ngrok-window', $workRoot)) {" in probe, (
        "права выдаются на весь путь: проход по родителям до рабочего каталога"
    )
    assert "/grant ($ProbeUser + ':(X)')" in probe
    assert "/grant ($ProbeUser + ':(OI)(CI)M')" in probe
    assert probe.index("/grant ($ProbeUser + ':(X)')") < probe.index("/grant ($ProbeUser + ':(OI)(CI)M')"), (
        "проход по пути выдаётся до записи в каталог вывода"
    )
