"""Отметки времени трёх записей аудита по ключу и контекст строки инъекции. Значения не печатаются."""
import os

ENG = r"C:\Perpl_onprem\logs\nssm-engine.out.log"
AUD = r"C:\Users\pplx_svc\AppData\Local\keychain-auth\audit.log"


def load(p):
    with open(p, encoding="utf-8", errors="replace") as f:
        return f.readlines()


def ac(t, w):
    return t.encode("ascii", "replace").decode("ascii").strip()[:w]


e = load(ENG)
print("ENGCTX")
for i in range(5, 12):
    if i < len(e):
        print(str(i + 1) + ">" + ac(e[i], 92))

a = load(AUD)
for i, l in enumerate(a, 1):
    if "DEEPSEEK" in l:
        env = "prod" if "production" in l else ("stg" if "staging" in l else "q")
        print("L" + str(i) + env + ">" + ac(l, 58))
