"""Добавление записи журнала в план с резервом и самопроверкой кодировки."""
import datetime
import hashlib
import os
import shutil

DOCS = r"C:\Perpl_onprem\docs"
PLAN = os.path.join(DOCS, "perpl-plan-dovodki-laptop2.md")
BAKD = r"C:\Perpl_onprem\state\backup"

TXT = """
## Журнал. 23.12.2026: правило оператора и замена ограничителя

1. Правило оператора: этапы идут сразу по готовности. Заранее спланированные временные окна не назначаются. Наблюдения и проверки идут параллельно этапам и не являются их предусловием.
2. Исполнение: замена ограничителя выполнена 23.12.2026 в 09:53:20-09:53:25 UTC немедленно по готовности, по наряду архитектора. Окно после сводки 00:10 отменено тем же правилом. Пункты 73 и 79 журнала считать исполненными с этой оговоркой.
3. Источник суточной сводки: state\limitguard-mark.jsonl, где каждая запись обращения имеет категорию. state\limitguard.jsonl содержит только служебные события и обращения не пишет. В сводке обязательна пометка частичного охвата: разметка началась 23.12.2026 09:53:25Z, период счётных суток с 00:07:41 до 09:53:25 в разметке отсутствует и восстановлению по обращениям не подлежит.
4. Версия документа поднята, запись в changelog внесена, снимок перерегистрирован по живому файлу.
"""


def fh(p):
    b = open(p, "rb").read()
    return str(len(b)) + "/" + hashlib.sha256(b).hexdigest()[:16].upper()


print("PRE " + fh(PLAN))
st = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%S")
bak = os.path.join(BAKD, "perpl-plan-dovodki-laptop2.md." + st + ".bak")
shutil.copyfile(PLAN, bak)
print("BAK " + os.path.basename(bak) + " " + fh(bak))
old = open(PLAN, encoding="utf-8").read()
sep = "" if old.endswith("\n") else "\n"
open(PLAN, "w", encoding="utf-8", newline="\n").write(old + sep + TXT)
new = open(PLAN, encoding="utf-8").read()
print("POST " + fh(PLAN))
print("EQ=" + str(new.endswith(TXT)))
print("MD5LEN=" + str(len(TXT)))
print("ENC=" + TXT[:16].encode("unicode_escape").decode("ascii"))
