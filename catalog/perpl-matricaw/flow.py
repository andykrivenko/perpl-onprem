import datetime
import hashlib
import json
import os
import shutil
import time
from prefect import flow

B = chr(92)
D = "C:" + B + "Perpl_onprem" + B + "docs" + B
DOC = D + "perpl-matrica-zavisimostei-sluzhb.md"
REG = D + "perpl-docs-registry.json"
CHG = D + "perpl-docs-changelog.md"
TEXT = "# Матрица зависимостей критичных служб стека Perpl_onprem\n\nВерсия 1.0.0. Дата 2026-12-24. Владелец: архитектор стека.\n\nНазначение: описать, из чего состоит критичная инфраструктура узла laptop_2, в каком порядке она поднимается, по какому признаку считается живой и как её поднимать автоматически по образцу сторожа движка. Документ описательный: службы, задачи и конфигурация туннеля не менялись.\n\n## 1. Живой снимок служб\n\nСнимок получен запросом к службам Windows 24.12.2026. Формат строки: имя | состояние | тип запуска | учётная запись | как запущена.\n\n- perpl-engine | Running | Auto | .\\perpl_eng | nssm.exe\n- perpl-bridge | Running | Auto | .\\perpl_svc | nssm.exe\n- perpl-limit | Running | Auto | LocalSystem | nssm.exe\n- perpl-prefect | Running | Auto | LocalSystem | nssm.exe\n- perpl-worker | Running | Auto | LocalSystem | nssm.exe\n- ngrok | Running | Auto | LocalSystem | ngrok.exe service run --config state\\ngrok-service.yml\n- AgentSecretsPostgres | Running | Auto | .\\pplx_svc | pg_ctl.exe runservice с каталогом state\\pgsql-data\n- AgentSecretsAPI | Running | Auto | .\\pplx_svc | nssm.exe\n- AgentSecretsOpaque | Running | Auto | .\\pplx_svc | nssm.exe\n- AgentSecretsKeychain | Running | Auto | LocalSystem | nssm.exe\n\nВсе десять служб в состоянии Running с типом запуска Auto. Это значит, что после перезагрузки узел поднимает их сам, но порядок подъёма задан только службами Windows, а не нашими правилами.\n\n## 2. Порядок подъёма по смыслу зависимостей\n\nПорядок выведен из ролей служб. Жёсткие зависимости в службах Windows не прописывались, отдельная проверка порядка не проводилась.\n\n1. AgentSecretsPostgres: хранилище данных, без него остальные части хранилища бесполезны.\n2. AgentSecretsAPI и AgentSecretsOpaque: прикладная часть хранилища поверх базы.\n3. AgentSecretsKeychain: выдача ключей по именованному каналу, нужна движку и мосту.\n4. perpl-engine: движок, читает ключ из хранилища при старте.\n5. perpl-bridge и perpl-limit: мост и ограничитель запросов.\n6. perpl-prefect и perpl-worker: расписания и работник заданий.\n7. ngrok: внешний вход, поднимается последним, чтобы не публиковать неготовый узел.\n\n## 3. Признак жизни\n\n- Движок: ответ HTTP на порту 4096. Живыми считаются коды 200, 401, 403, 405, порог три отказа подряд (параметр probe в baseline).\n- Prefect: ответ по адресу http://127.0.0.1:4200/api (параметр network.prefect_api_url).\n- Ограничитель: слушает порт 8099 (параметр limitguard.listen_port), вышестоящий порт 8100.\n- Мост: в baseline записан порт 8099 как network.bridge_port. Значение совпадает с портом ограничителя; стык не проверялся, при работе сторожей это надо развести.\n- Туннель: локальный веб-адрес 127.0.0.1:4040 (параметр network.ngrok_web_addr).\n- Хранилище ключей: именованный канал \\\\.\\pipe\\keychain-auth. Признак исправности — проверка допуска возвращает длину ключа больше нуля; пустая длина означает отказ.\n- Хранилище данных: состояние Running у AgentSecretsPostgres и ответ прикладной части хранилища.\n\n## 4. Автоподъём, который есть сейчас\n\n- Движок: задача \\perpl-watchdog-engine, период 2 минуты, льготное время на запуск 5 минут, защита от повторов 3 минуты, журнал logs\\watchdog-engine.log. Живые тики 10:28:18 и 10:30:19 с записью CHECK state=ok.\n- Остальные девять служб автоподъёма не имеют: в планировщике задач есть только задачи по расписаниям и переключениям, задачи-сторожа для них нет.\n- В планировщике также стоят отключёнными задачи perpl-heartbeat, perpl-mcp-bridge, perpl-ngrok, perpl-opencode, perpl-prefect. Их отключённое состояние — не дефект, а следствие перевода на службы.\n\n## 5. Что предлагается сделать (проект, не выполнено)\n\n1. Одна задача-сторож на каждую критичную службу по образцу сторожа движка: проверка признака жизни, перезапуск через nssm после трёх отказов подряд, льготное время после старта, защита от повторов, запись в отдельный журнал.\n2. Проверять в порядке зависимостей: сначала AgentSecretsPostgres, затем AgentSecretsKeychain, затем движок, затем мост и ограничитель, затем Prefect и работник, затем туннель.\n3. Запретить сторожам перезапускать службы из оболочки самого движка: это уже реализовано в сторожа движка отдельным кодом отказа, правило надо перенести на новые сторожа.\n4. Развести порт моста и порт ограничителя, иначе признаки жизни двух служб неразличимы.\n5. Ввести общий журнал подъёмов и единый счётчик повторов, чтобы отличить разовый сбой от петли перезапусков.\n\n## 6. Границы документа\n\nДокумент только описывает состояние и предлагает порядок. Ни одна служба, задача и настройка туннеля не изменялась. Любое изменение оформляется отдельным пакетом с копией, проверкой и откатом.\n\n## 7. Чем подтверждается\n\n- Снимок служб и задач: запрос к службам Windows и планировщику на узле 24.12.2026, десять служб Running Auto, список задач с состояниями.\n- Сторож движка: журнал logs\\watchdog-engine.log, записи CHECK state=ok в 10:28:18 и 10:30:19.\n- Порты и пороги: baseline параметров стека, версия 3 от 24.12.2026.\n- Проверка допуска хранилища: прогон гейта, verdict=OK, длина ключа больше нуля.\n"

@flow(name="perpl-matricaw")
def perpl_matricaw():
    ts = time.strftime("%Y%m%d-%H%M%S")
    data = TEXT.encode("utf-8")
    with open(DOC, "wb") as f:
        f.write(data)
    with open(DOC, "r", encoding="utf-8") as f:
        back = f.read()
    print("DOC size=" + str(len(data)) + " lines=" + str(len(back.splitlines())) + " ok=" + str(back == TEXT))
    shutil.copy2(REG, REG + ".bak-" + ts)
    with open(REG, "r", encoding="utf-8") as f:
        reg = json.load(f)
    ids = [d.get("id") for d in reg.get("documents", [])]
    if "perpl-matrica-zavisimostei-sluzhb" in ids:
        print("ALREADY")
    else:
        reg["documents"].append({
            "id": "perpl-matrica-zavisimostei-sluzhb",
            "file": "perpl-matrica-zavisimostei-sluzhb.md",
            "title": "\u041c\u0430\u0442\u0440\u0438\u0446\u0430 \u0437\u0430\u0432\u0438\u0441\u0438\u043c\u043e\u0441\u0442\u0435\u0439 \u043a\u0440\u0438\u0442\u0438\u0447\u043d\u044b\u0445 \u0441\u043b\u0443\u0436\u0431 \u0441\u0442\u0435\u043a\u0430 Perpl_onprem",
            "version": "1.0.0",
            "registered": "2026-12-24",
            "revised": None,
            "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest().upper(),
        })
    reg["registry_version"] = "2.14.0"
    reg["generated"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    tmp = REG + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(reg, f, ensure_ascii=False, indent=1)
    os.replace(tmp, REG)
    with open(REG, "r", encoding="utf-8") as f:
        chk = json.load(f)
    print("REG 2.14.0 docs=" + str(len(chk.get("documents", []))))
    shutil.copy2(CHG, CHG + ".bak-" + ts)
    with open(CHG, "r", encoding="utf-8") as f:
        lines = f.read().splitlines()
    entry = ["## [perpl-matrica-zavisimostei-sluzhb 1.0.0] - 2026-12-24", "", "- perpl-matrica-zavisimostei-sluzhb.md: \u0432\u0435\u0440\u0441\u0438\u044f 1.0.0. \u041c\u0430\u0442\u0440\u0438\u0446\u0430 \u0437\u0430\u0432\u0438\u0441\u0438\u043c\u043e\u0441\u0442\u0435\u0439 \u0434\u0435\u0441\u044f\u0442\u0438 \u043a\u0440\u0438\u0442\u0438\u0447\u043d\u044b\u0445 \u0441\u043b\u0443\u0436\u0431: \u043f\u043e\u0440\u044f\u0434\u043e\u043a \u043f\u043e\u0434\u044a\u0451\u043c\u0430, \u043f\u0440\u0438\u0437\u043d\u0430\u043a\u0438 \u0436\u0438\u0437\u043d\u0438, \u0441\u043e\u0441\u0442\u043e\u044f\u043d\u0438\u0435 \u0430\u0432\u0442\u043e\u043f\u043e\u0434\u044a\u0451\u043c\u0430 \u0438 \u043f\u0440\u043e\u0435\u043a\u0442 \u0441\u0442\u043e\u0440\u043e\u0436\u0435\u0439. \u0421\u043b\u0443\u0436\u0431\u044b \u043d\u0435 \u0438\u0437\u043c\u0435\u043d\u044f\u043b\u0438\u0441\u044c.", ""]
    idx = 0
    for i, l in enumerate(lines):
        if l.startswith("## ["):
            idx = i
            break
    new = lines[:idx] + entry + lines[idx:]
    with open(CHG, "w", encoding="utf-8", newline=chr(10)) as f:
        f.write(chr(10).join(new) + chr(10))
    print("CHG " + str(len(lines)) + " -> " + str(len(new)))

if __name__ == "__main__":
    perpl_matricaw()
