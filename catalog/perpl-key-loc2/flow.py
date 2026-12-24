"""Строки инъекции ключа и записи аудита по средам. Вывод в чистом ASCII. Значения не печатаются."""
import os

ENG = r"C:\Perpl_onprem\logs\nssm-engine.out.log"
AUD = r"C:\Users\pplx_svc\AppData\Local\keychain-auth\audit.log"


def clean(t, w):
    return t.strip()[:w].encode("ascii", "replace").decode("ascii")


def scan(path, words, lo=0, hi=10 ** 9, maxout=12, width=150):
    if not os.path.exists(path):
        print("MISSING " + os.path.basename(path))
        return
    total = 0
    hits = []
    with open(path, encoding="utf-8", errors="replace") as f:
        for i, line in enumerate(f, 1):
            total = i
            if i < lo or i > hi:
                continue
            if any(w in line for w in words):
                hits.append((i, clean(line, width)))
    print("FILE " + os.path.basename(path) + " LINES=" + str(total) + " HITS=" + str(len(hits)))
    for ln, txt in hits[-maxout:]:
        print(str(ln) + "|" + txt)


print("== ENG ==")
scan(ENG, ["Injecting", "SEC-403", "No secrets found", "Re-authoriz"], 0, 10 ** 9, 14, 130)
print("== AUD 980-1571 ==")
scan(AUD, ["DEEPSEEK_API_KEY", "staging", "production"], 980, 1571, 14, 130)
print("== AUD DEEPSEEK ALL ==")
scan(AUD, ["DEEPSEEK_API_KEY"], 0, 10 ** 9, 10, 130)
