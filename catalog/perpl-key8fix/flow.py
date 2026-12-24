import hashlib
import json
import os
from prefect import flow

EDITS = [
    ("C:/Perpl_onprem/docs/perpl-plan-dovodki-laptop2.md", 664, "8. \u0412\u043d\u0435\u0448\u043d\u0438\u0435 \u043a\u043b\u044e\u0447\u0438 \u0432 \u0445\u0440\u0430\u043d\u0438\u043b\u0438\u0449\u0435 \u043e\u0442\u0441\u0443\u0442\u0441\u0442\u0432\u0443\u044e\u0442: \u043a\u043b\u044e\u0447 \u043c\u043e\u0434\u0435\u043b\u0438 \u0440\u0430\u0441\u0441\u0443\u0436\u0434\u0435\u043d\u0438\u0439, \u0434\u043e\u0441\u0442\u0443\u043f \u043a \u043f\u043e\u0447\u0442\u0435, \u043a\u043b\u044e\u0447 \u042f\u043d\u0434\u0435\u043a\u0441, \u0442\u043e\u043a\u0435\u043d \u0442\u0435\u043b\u0435\u0433\u0440\u0430\u043c-\u0431\u043e\u0442\u0430. \u0418\u0445 \u0432\u043d\u043e\u0441\u0438\u0442 \u0432\u043b\u0430\u0434\u0435\u043b\u0435\u0446; \u0443 \u0434\u043e\u043d\u043e\u0440\u0430 \u0438\u0445 \u0442\u043e\u0436\u0435 \u043d\u0435\u0442. \u041f\u043e\u043a\u0430 \u043e\u043d\u0438 \u043d\u0435 \u043d\u0443\u0436\u043d\u044b \u043d\u0438 \u043e\u0434\u043d\u043e\u043c\u0443 \u0448\u0430\u0433\u0443, \u043a\u0440\u043e\u043c\u0435 \u043a\u043b\u044e\u0447\u0430 Perplexity: \u043e\u043d \u043f\u043e\u0442\u0440\u0435\u0431\u0443\u0435\u0442\u0441\u044f \u044d\u0442\u0430\u043f\u0443 7.3.", "8. \u0412\u043d\u0435\u0448\u043d\u0438\u0435 \u043a\u043b\u044e\u0447\u0438 \u0432 \u0445\u0440\u0430\u043d\u0438\u043b\u0438\u0449\u0435 \u043e\u0442\u0441\u0443\u0442\u0441\u0442\u0432\u0443\u044e\u0442: \u043a\u043b\u044e\u0447 \u043c\u043e\u0434\u0435\u043b\u0438 \u0440\u0430\u0441\u0441\u0443\u0436\u0434\u0435\u043d\u0438\u0439, \u0434\u043e\u0441\u0442\u0443\u043f \u043a \u043f\u043e\u0447\u0442\u0435, \u043a\u043b\u044e\u0447 \u042f\u043d\u0434\u0435\u043a\u0441, \u0442\u043e\u043a\u0435\u043d \u0442\u0435\u043b\u0435\u0433\u0440\u0430\u043c-\u0431\u043e\u0442\u0430. \u0418\u0445 \u0432\u043d\u043e\u0441\u0438\u0442 \u0432\u043b\u0430\u0434\u0435\u043b\u0435\u0446; \u0443 \u0434\u043e\u043d\u043e\u0440\u0430 \u0438\u0445 \u0442\u043e\u0436\u0435 \u043d\u0435\u0442. \u041d\u0438 \u043e\u0434\u0438\u043d \u0448\u0430\u0433 \u0438\u0445 \u043f\u043e\u043a\u0430 \u043d\u0435 \u0442\u0440\u0435\u0431\u0443\u0435\u0442. \u041a\u043b\u044e\u0447 Perplexity \u043d\u0435 \u043d\u0443\u0436\u0435\u043d \u043d\u0438 \u043e\u0434\u043d\u043e\u043c\u0443 \u0448\u0430\u0433\u0443: \u044d\u0442\u0430\u043f 7.3 \u043f\u043e\u0434\u043a\u043b\u044e\u0447\u0430\u0435\u0442 Perplexity \u0447\u0435\u0440\u0435\u0437 MCP-\u043a\u043e\u043d\u043d\u0435\u043a\u0442\u043e\u0440, \u0432\u0445\u043e\u0434 \u0432\u043b\u0430\u0434\u0435\u043b\u044c\u0446\u0430 \u043e\u0434\u0438\u043d \u0440\u0430\u0437 \u0432 \u0431\u0440\u0430\u0443\u0437\u0435\u0440\u0435 \u043d\u0430 \u0443\u0437\u043b\u0435 \u043f\u043e OAuth 2.1 \u0441 PKCE, \u043e\u0431\u043b\u0430\u0441\u0442\u044c asi:query, \u0430 \u043a\u043b\u044e\u0447 API \u044d\u0442\u0438\u043c \u0441\u0435\u0440\u0432\u0435\u0440\u043e\u043c \u043e\u0442\u043a\u043b\u043e\u043d\u044f\u0435\u0442\u0441\u044f."),
    ("C:/Perpl_onprem/docs/perpl-plan-dovodki-laptop2.md", 784, "| 7.3 | \u0412\u043d\u043e\u0441\u0438\u0442 \u043a\u043b\u044e\u0447 Perplexity \u0432 \u0445\u0440\u0430\u043d\u0438\u043b\u0438\u0449\u0435 \u0441\u0435\u043a\u0440\u0435\u0442\u043e\u0432 | \u0432\u0432\u043e\u0434 \u0437\u043d\u0430\u0447\u0435\u043d\u0438\u044f \u0432 \u0444\u043e\u0440\u043c\u0435 \u0432\u0432\u043e\u0434\u0430 \u043a\u043b\u044e\u0447\u0435\u0439, \u0431\u0435\u0437 \u043a\u043e\u043c\u0430\u043d\u0434 |", "| 7.3 | \u0412\u0445\u043e\u0434\u0438\u0442 \u0432 Perplexity \u0447\u0435\u0440\u0435\u0437 MCP-\u043a\u043e\u043d\u043d\u0435\u043a\u0442\u043e\u0440 | \u0432\u0445\u043e\u0434 \u0432\u043b\u0430\u0434\u0435\u043b\u044c\u0446\u0430 \u043e\u0434\u0438\u043d \u0440\u0430\u0437 \u0432 \u0431\u0440\u0430\u0443\u0437\u0435\u0440\u0435 \u043d\u0430 \u0443\u0437\u043b\u0435, OAuth 2.1 \u0441 PKCE, \u043e\u0431\u043b\u0430\u0441\u0442\u044c asi:query, \u043a\u043b\u044e\u0447 API \u043d\u0435 \u0442\u0440\u0435\u0431\u0443\u0435\u0442\u0441\u044f |"),
    ("C:/Perpl_onprem/docs/perpl-paket-admin-laptop2.md", 63, "- \u041a\u043b\u044e\u0447 Perplexity \u0434\u043b\u044f \u0441\u0435\u0440\u0432\u0435\u0440\u0430 API MCP, \u0435\u0441\u043b\u0438 \u043e\u0441\u0442\u0430\u0432\u043b\u044f\u0435\u043c \u0432\u0442\u043e\u0440\u043e\u0439 \u043f\u043b\u0430\u0433\u0438\u043d: \u0432\u0432\u043e\u0434 \u0437\u043d\u0430\u0447\u0435\u043d\u0438\u044f \u0432 \u043f\u0430\u043d\u0435\u043b\u0438, \u0431\u0435\u0437 \u043a\u043e\u043c\u0430\u043d\u0434. \u042d\u0442\u043e \u0442\u043e\u0436\u0435 \u044d\u0442\u0430\u043f 7.3.", "- \u041a\u043b\u044e\u0447 Perplexity \u043d\u0435 \u043d\u0443\u0436\u0435\u043d: \u044d\u0442\u0430\u043f 7.3 \u043f\u043e\u0434\u043a\u043b\u044e\u0447\u0430\u0435\u0442 Perplexity \u0447\u0435\u0440\u0435\u0437 MCP-\u043a\u043e\u043d\u043d\u0435\u043a\u0442\u043e\u0440, \u0432\u043b\u0430\u0434\u0435\u043b\u0435\u0446 \u043e\u0434\u0438\u043d \u0440\u0430\u0437 \u0432\u0445\u043e\u0434\u0438\u0442 \u0432 \u0431\u0440\u0430\u0443\u0437\u0435\u0440\u0435 \u043d\u0430 \u0443\u0437\u043b\u0435 \u043f\u043e OAuth, \u043a\u043b\u044e\u0447 API \u044d\u0442\u0438\u043c \u0441\u0435\u0440\u0432\u0435\u0440\u043e\u043c \u043e\u0442\u043a\u043b\u043e\u043d\u044f\u0435\u0442\u0441\u044f. \u042d\u0442\u043e \u0442\u043e\u0436\u0435 \u044d\u0442\u0430\u043f 7.3."),
    ("C:/Perpl_onprem/docs/perpl-paket-admin-laptop2.md", 73, "- \u042d\u0442\u0430\u043f 7.3, \u0432\u0442\u043e\u0440\u043e\u0439 \u043f\u043b\u0430\u0433\u0438\u043d: \u043a\u043b\u044e\u0447 Perplexity \u0432 \u0445\u0440\u0430\u043d\u0438\u043b\u0438\u0449\u0435, \u0432\u0432\u043e\u0434 \u0447\u0435\u0440\u0435\u0437 \u043f\u0430\u043d\u0435\u043b\u044c.", "- \u042d\u0442\u0430\u043f 7.3, \u0432\u0442\u043e\u0440\u043e\u0439 \u043f\u043b\u0430\u0433\u0438\u043d: \u0432\u0445\u043e\u0434 \u0432\u043b\u0430\u0434\u0435\u043b\u044c\u0446\u0430 \u0432 Perplexity \u0447\u0435\u0440\u0435\u0437 MCP-\u043a\u043e\u043d\u043d\u0435\u043a\u0442\u043e\u0440 \u0432 \u0431\u0440\u0430\u0443\u0437\u0435\u0440\u0435 \u043d\u0430 \u0443\u0437\u043b\u0435, \u0437\u043d\u0430\u0447\u0435\u043d\u0438\u0435 \u043a\u043b\u044e\u0447\u0430 \u043d\u0435 \u0432\u0432\u043e\u0434\u0438\u0442\u0441\u044f.")
]
REG = "C:/Perpl_onprem/docs/perpl-docs-registry.json"
CHG = "C:/Perpl_onprem/docs/perpl-docs-changelog.md"
TODAY = "2026-12-24"
NL = chr(10)

def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest().upper()

def bump(v):
    p = v.split(".")
    try:
        p[-1] = str(int(p[-1]) + 1)
    except Exception:
        p = [v, "1"]
    return ".".join(p)

@flow
def perpl_key8fix():
    changed = {}
    for p, n, exp, nw in EDITS:
        with open(p, "r", encoding="utf-8") as f:
            raw = f.read()
        lines = raw.splitlines()
        cur = lines[n - 1] if n <= len(lines) else ""
        if cur != exp:
            print("MISMATCH " + os.path.basename(p) + ":" + str(n) + " got=" + json.dumps(cur[:200], ensure_ascii=True))
            continue
        lines[n - 1] = nw
        tail = NL if raw.endswith(NL) else ""
        with open(p, "w", encoding="utf-8", newline="") as f:
            f.write(NL.join(lines) + tail)
        changed[p] = True
        print("EDIT ok " + os.path.basename(p) + ":" + str(n))
    with open(REG, "r", encoding="utf-8") as f:
        reg = json.load(f)
    docs = reg.get("documents")
    items = docs if isinstance(docs, list) else list((docs or {}).values())
    bumped = []
    for doc in items:
        if not isinstance(doc, dict):
            continue
        p = "C:/Perpl_onprem/docs/" + str(doc.get("file", ""))
        if p not in changed:
            continue
        oldv = str(doc.get("version", "0.0.0"))
        newv = bump(oldv)
        with open(p, "r", encoding="utf-8") as f:
            lines = f.read().splitlines()
        hit = -1
        for i in range(min(60, len(lines))):
            if oldv in lines[i]:
                lines[i] = lines[i].replace(oldv, newv, 1)
                hit = i + 1
                break
        if hit > 0:
            with open(p, "w", encoding="utf-8", newline="") as f:
                f.write(NL.join(lines) + NL)
        doc["version"] = newv
        doc["revised"] = TODAY
        doc["size"] = os.path.getsize(p)
        doc["sha256"] = sha(p)
        bumped.append(dict(id=doc.get("id"), file=doc.get("file"), ver=newv, size=doc["size"], sha=doc["sha256"][:16], verline=hit))
    reg["registry_version"] = bump(str(reg.get("registry_version", "2.0.0")))
    with open(REG, "w", encoding="utf-8") as f:
        json.dump(reg, f, ensure_ascii=False, indent=2)
    print("REGVER " + reg["registry_version"])
    for b in bumped:
        print("DOC " + json.dumps(b, ensure_ascii=True))
    with open(CHG, "r", encoding="utf-8") as f:
        cl = f.read().splitlines()
    print("CHGN " + str(len(cl)))
    for i in range(min(12, len(cl))):
        print("CHGH " + json.dumps(cl[i], ensure_ascii=True))

if __name__ == "__main__":
    perpl_key8fix()
