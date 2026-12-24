import hashlib
import os
import shutil
import time

P = r"C:\Perpl_onprem\catalog\perpl-params-edit\flow.py"
BK = r"C:\Perpl_onprem\state\backup"
ts = time.strftime("%Y%m%d-%H%M%S")
RU = "Предел"

NEW = [
    ("limitguard.requests_per_minute", "предел обращений в минуту, штук"),
    ("limitguard.burst", "запас обращений на всплеск, штук"),
    ("limitguard.call_bytes", "предел объёма одного обращения, байт"),
    ("limitguard.concurrent", "предел одновременных обращений, штук"),
    ("limitguard.mode", "режим ограничителя: count или enforce"),
    ("limitguard.listen_port", "порт, который слушает ограничитель"),
    ("limitguard.upstream_port", "порт моста за ограничителем"),
    ("limitguard.journal_path", "файл журнала ограничителя"),
    ("retention.limitguard_journal_days", "срок хранения журнала ограничителя, дней"),
]

try:
    if len(RU) != 6 or ord(RU[0]) != 1055:
        raise RuntimeError("ENCODING len=" + str(len(RU)))
    with open(P, "rb") as f:
        raw = f.read()
    text = raw.decode("utf-8")
    eol = "\r\n" if "\r\n" in text[:4000] else "\n"
    if text.count("WHITE = {") != 1:
        raise RuntimeError("ANCHOR WHITE count=" + str(text.count("WHITE = {")))
    i = text.index("WHITE = {")
    close = text.index(eol + "}", i) + len(eol)
    if text[close] != "}":
        raise RuntimeError("ANCHOR close mismatch")
    line2 = text.index(eol, i) + len(eol)
    k = line2
    while k < len(text) and text[k] == " ":
        k += 1
    indent = text[line2:k]
    if len(indent) < 1 or len(indent) > 12:
        raise RuntimeError("INDENT bad len=" + str(len(indent)))
    for key, _ in NEW:
        if key in text:
            raise RuntimeError("DUP " + key)
    block = eol.join([indent + '"' + key + '": "' + desc + '",' for key, desc in NEW]) + eol
    new_text = text[:close] + block + text[close:]
    compile(new_text, P, "exec")
    print("COMPILE=ok indent=" + str(len(indent)) + " eol_crlf=" + str(eol == "\r\n"))
    print("NEW_KEYS=" + str(len(NEW)) + " limitguard_in_file=" + str(new_text.count("limitguard.")))
    os.makedirs(BK, exist_ok=True)
    shutil.copy2(P, os.path.join(BK, "perpl-params-edit.flow.py." + ts + ".bak"))
    with open(P, "wb") as f:
        f.write(new_text.encode("utf-8"))
    with open(P, "rb") as f:
        chk = f.read()
    compile(chk.decode("utf-8"), P, "exec")
    print("SIZE before=" + str(len(raw)) + " after=" + str(len(chk)))
    print("SHA after=" + hashlib.sha256(chk).hexdigest().upper()[:16])
    print("BACKUP_TS=" + ts)
    print("DONE_WHITE")
except Exception as e:
    print("ABORT|" + str(type(e).__name__) + " " + str(e)[:300])
print("RC 0")
