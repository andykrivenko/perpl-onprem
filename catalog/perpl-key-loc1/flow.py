"""Строки инъекции ключа в журнале движка и записи аудита по средам. Значения не печатаются."""
import os

ENG = r"C:\Perpl_onprem\logs\nssm-engine.out.log"
AUD = r"C:\Users\pplx_svc\AppData\Local\keychain-auth\audit.log"


def scan(path, words, lo=0, hi=10 ** 9, maxout=12, width=180):
    if not os.path.exists(path):
        print("MISSING " + path)
        return
    total = 0
    hits = []
    with open(path, encoding="utf-8", errors="replace") as f:
        for i, line in enumerate(f, 1):
            total = i
            if i < lo or i > hi:
                continue
            if any(w in line for w in words):
                hits.append((i, line.strip()[:width]))
    print("FILE " + os.path.basename(path) + " LINES=" + str(total) + " HITS=" + str(len(hits)))
    for ln, txt in hits[-maxout:]:
        print(str(ln) + " | " + txt)


print("== ENGINE LOG ==")
scan(ENG, ["Injecting", "SEC-403", "No secrets found", "Re-authorizing"])
print("== AUDIT 980-1571 ==")
scan(AUD, ["DEEPSEEK_API_KEY", "staging", "production"], 980, 1571, 14, 150)
print("== AUDIT ALL DEEPSEEK+STAGING ==")
scan(AUD, ["DEEPSEEK_API_KEY"], 0, 10 ** 9, 12, 150)
