import datetime
import hashlib
import json
import os
import shutil
import time
from prefect import flow

B = chr(92)
D = "C:" + B + "Perpl_onprem" + B + "docs" + B
DOC = D + "perpl-paket-repozitoriya-6-1.md"
REG = D + "perpl-docs-registry.json"
CHG = D + "perpl-docs-changelog.md"
HB = "C:" + B + "Perpl_onprem" + B + "state" + B + "ops" + B + "session-heartbeat.txt"
TEXT = "# Пакет для этапа 6.1: состав закрытого репозитория\n\nВерсия 1.0.0. Дата 2026-12-24. Владелец: архитектор стека.\n\nНазначение: подготовить содержимое закрытого репозитория продукта. Сам репозиторий на GitHub создаёт архитектор; здесь только состав, реестр файлов и правило проверки на секреты. Ничего не выкладывалось, ни один файл не перемещался.\n\n## 1. Измеренная картина каталога\n\nЗамер 24.12.2026 по каталогу C:\\Perpl_onprem: число файлов и суммарный размер по верхним каталогам.\n\n- bin: 15 файлов, 20 084 130 байт\n- bootstrap: 7 файлов, 63 679 байт\n- build: 3 файла, 2 262 байта\n- catalog: 542 файла, 806 536 байт\n- config: 2 файла, 733 байта\n- docs: 54 файла, 1 756 633 байта\n- installer: 25 файлов, 144 723 байта\n- instructions: 1 файл, 6 158 байт\n- logs: 133 файла, 8 215 653 байта\n- manifests: 2 файла, 5 873 байта\n- plans: 1 файл, 4 397 байт\n- releases: 79 324 файла, 2 650 031 133 байта\n- roles: 2 файла, 3 671 байт\n- server: 2 файла, 5 329 байт\n- state: 2 694 файла, 529 671 976 байт\n- tests: 3 файла, 22 694 байта\n- tools: 37 файлов, 471 365 байт\n- .agent: 1 файл, 7 155 байт\n- .agentsecrets: 1 файл, 329 байт\n- data: 0 файлов\n\nВ корне лежат: README.md 8 591 байт, .gitignore 85 байт, .env.example 548 байт, probe-out.txt 7 168 байт, stop 22 байта, а также файл с пустым именем размером 0.\n\n## 2. Что входит в репозиторий\n\n- catalog: описания потоков, 542 файла, 806 КБ. Входит, но перед выкладкой разобрать: часть каталогов это разовые диагностические потоки, их место в отдельном архиве, а не в продукте.\n- docs: 54 файла, 1,76 МБ. Входит целиком, это документация продукта, включая карту работ и матрицу служб.\n- tools: 37 файлов, 471 КБ. Входит, это рабочие скрипты.\n- installer: 25 файлов, 145 КБ. Входит, установщики служб и расписаний.\n- bootstrap: 7 файлов, 64 КБ. Входит.\n- config: 2 файла, 733 байта. Входит после проверки, что там нет значений ключей.\n- manifests: 2 файла, 5,9 КБ. Входит.\n- roles: 2 файла, 3,7 КБ. Входит.\n- server: 2 файла, 5,3 КБ. Входит.\n- tests: 3 файла, 22,7 КБ. Входит.\n- instructions и plans: по одному файлу. Входит, если это правила и план продукта, а не личные заметки.\n- build: 3 файла, 2,3 КБ. Входит.\n- README.md, .gitignore, .env.example. Входят, .env.example только как образец без значений.\n- bin: 15 файлов, 20 МБ. По размеру это в основном двоичные файлы. Двоичные не входят: они ставятся установщиком и берутся из releases. Разбор по файлам — отдельный шаг.\n\n## 3. Что исключается и почему\n\n- state: 2 694 файла, 530 МБ. Состояние узла, параметры, версии, журналы, копии. Не входит.\n- releases: 79 324 файла, 2,65 ГБ. Готовые сборки и окружения. Не входит, ставится отдельно.\n- logs: 133 файла, 8,2 МБ. Журналы работы. Не входит.\n- .agentsecrets: 329 байт. Служебные данные хранилища. Не входит никогда.\n- probe-out.txt 7 168 байт и stop 22 байта: мусор диагностики, не входит.\n- файл с пустым именем: мусор, не входит.\n- data: пусто, входит только пустой каталог с описанием назначения, если он нужен продукту.\n- любые файлы видов .env, *.bak-*, *.saved, *.pfx, *.pem, *secret*, *credential*: не входят никогда.\n\n## 4. Предлагаемый .gitignore\n\nstate/, logs/, releases/, .agentsecrets/, data/, probe-out.txt, stop, *.bak-*, *.saved, .env, *.pfx, *.pem, __pycache__/, *.pyc\n\n## 5. Правило проверки на секреты перед выкладкой\n\nПорядок обязательный, каждый шаг с записью результата.\n\n1. Собрать список файлов к выкладке и отсеять по разделу 3. Файл, попавший под запрет, не выкладывается даже при чистом содержимом.\n2. Прогнать поиск по содержимому: строки вида API_KEY, SECRET, TOKEN, PASSWORD, BEARER, sk-, authtoken, PRIVATE KEY, а также длинные строки из 32 и более символов без пробелов в файлах конфигурации. Совпадение по имени переменной без значения не блокирует, совпадение со значением блокирует.\n3. Отдельно проверить config, .env.example и все json: там не должно быть значений, только имена.\n4. Отдельно проверить docs: в документах не должно быть значений ключей, паролей и токенов, только имена и длины.\n5. Прогнать поиск по именам файлов на слова secret, credential, password, token, key. Каждое попадание разбирается вручную.\n6. Проверить размеры: файл больше 1 МБ требует отдельного решения, двоичный файл не выкладывается.\n7. Итог: отчёт с числом проверенных файлов, числом совпадений и решением. Любое необъяснённое совпадение блокирует выкладку целиком.\n8. После выкладки повторная проверка уже выложенного дерева тем же набором правил, чтобы поймать то, что не попало в первый список.\n\n## 6. Границы\n\nРепозиторий не создавался, ни один файл не копировался и не выкладывался. Разбор bin по файлам и разбор catalog на продукт и диагностику — отдельные шаги, они требуют решения архитектора.\n\n## 7. Чем подтверждается\n\nИзмерение каталога на узле 24.12.2026: число файлов и суммарные размеры по верхним каталогам и по файлам корня, записаны в разделе 1.\n"

@flow(name="perpl-repopack")
def perpl_repopack():
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    shutil.copy2(HB, HB + ".bak-" + time.strftime("%Y%m%d-%H%M%S"))
    with open(HB, "w", encoding="utf-8", newline=chr(10)) as f:
        f.write(now + " working" + chr(10))
        f.write("auto_prev=" + now + chr(10))
        f.write("agent=" + now + " status=working" + chr(10))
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
    if "perpl-paket-repozitoriya-6-1" in ids:
        print("ALREADY")
    else:
        reg["documents"].append({
            "id": "perpl-paket-repozitoriya-6-1",
            "file": "perpl-paket-repozitoriya-6-1.md",
            "title": "\u041f\u0430\u043a\u0435\u0442 \u0434\u043b\u044f \u044d\u0442\u0430\u043f\u0430 6.1: \u0441\u043e\u0441\u0442\u0430\u0432 \u0437\u0430\u043a\u0440\u044b\u0442\u043e\u0433\u043e \u0440\u0435\u043f\u043e\u0437\u0438\u0442\u043e\u0440\u0438\u044f",
            "version": "1.0.0",
            "registered": "2026-12-24",
            "revised": None,
            "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest().upper(),
        })
    reg["registry_version"] = "2.18.0"
    reg["generated"] = now
    tmp = REG + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(reg, f, ensure_ascii=False, indent=1)
    os.replace(tmp, REG)
    with open(REG, "r", encoding="utf-8") as f:
        chk = json.load(f)
    print("REG 2.18.0 docs=" + str(len(chk.get("documents", []))))
    shutil.copy2(CHG, CHG + ".bak-" + ts)
    with open(CHG, "r", encoding="utf-8") as f:
        cl = f.read().splitlines()
    entry = ["## [perpl-paket-repozitoriya-6-1 1.0.0] - 2026-12-24", "", "- perpl-paket-repozitoriya-6-1.md: \u0432\u0435\u0440\u0441\u0438\u044f 1.0.0. \u0421\u043e\u0441\u0442\u0430\u0432 \u0437\u0430\u043a\u0440\u044b\u0442\u043e\u0433\u043e \u0440\u0435\u043f\u043e\u0437\u0438\u0442\u043e\u0440\u0438\u044f \u043f\u043e \u0437\u0430\u043c\u0435\u0440\u0443 \u043a\u0430\u0442\u0430\u043b\u043e\u0433\u0430, \u043f\u0440\u0430\u0432\u0438\u043b\u043e \u043f\u0440\u043e\u0432\u0435\u0440\u043a\u0438 \u043d\u0430 \u0441\u0435\u043a\u0440\u0435\u0442\u044b \u0438 \u043f\u0440\u0435\u0434\u043b\u0430\u0433\u0430\u0435\u043c\u044b\u0439 .gitignore.", ""]
    idx = 0
    for i, l in enumerate(cl):
        if l.startswith("## ["):
            idx = i
            break
    nn = cl[:idx] + entry + cl[idx:]
    with open(CHG, "w", encoding="utf-8", newline=chr(10)) as f:
        f.write(chr(10).join(nn) + chr(10))
    print("CHG " + str(len(cl)) + " -> " + str(len(nn)))

if __name__ == "__main__":
    perpl_repopack()
