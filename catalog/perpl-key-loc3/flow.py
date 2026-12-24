"""Компактно: строка инъекции в журнале движка и среды, где встречается ключ, по аудиту. Значения не печатаются."""
import os

ENG = r"C:\Perpl_onprem\logs\nssm-engine.out.log"
AUD = r"C:\Users\pplx_svc\AppData\Local\keychain-auth\audit.log"


def load(p):
    with open(p, encoding="utf-8", errors="replace") as f:
        return f.readlines()


def ac(t):
    return t.encode("ascii", "replace").decode("ascii").strip()


e = load(ENG)
print("ENGN=" + str(len(e)))
for i, l in enumerate(e, 1):
    if "Injecting" in l:
        print("INJ" + str(i) + " " + ac(l)[:105])
    elif "SEC-403" in l:
        print("SEC" + str(i))
    elif "No secrets found" in l:
        print("NOS" + str(i))

a = load(AUD)
print("AUDN=" + str(len(a)))
rows = []
for i, l in enumerate(a, 1):
    if "DEEPSEEK" in l:
        env = "prod" if "production" in l else ("stg" if "staging" in l else "q")
        low = l.lower()
        op = "?"
        for w in ("create", "delete", "remove", "set", "write", "read", "list", "approve", "deny"):
            if w in low:
                op = w
                break
        rows.append(str(i) + env + ":" + op)
print("DC=" + str(len(rows)))
print(" ".join(rows[:34]))
