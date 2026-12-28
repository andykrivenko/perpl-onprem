import os
import json
import hashlib
import time
from prefect import flow

ROOT = "C:/Perpl_onprem"
MAN = ROOT + "/state/params/catalog-manifest.json"
JRN = ROOT + "/state/ops/catalogguard.jsonl"
STF = ROOT + "/state/ops/catalogguard-state.json"
ALM = ROOT + "/state/ops/catalogguard-alarm.txt"
ALARM_LINES = 20


def now_s():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(65536), b""):
            h.update(c)
    return h.hexdigest().upper()


def load_manifest(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            m = json.load(f)
    except Exception:
        return None
    if not isinstance(m, dict) or not isinstance(m.get("entries"), list):
        return None
    return m


def listed(man):
    out = {}
    for e in man.get("entries", []):
        if not isinstance(e, dict):
            continue
        mod = str(e.get("module") or "").strip()
        fil = str(e.get("file") or "").strip()
        if not mod or not fil:
            continue
        out[mod + "/" + fil] = {"size": e.get("size"), "sha256": str(e.get("sha256") or "").upper()}
    return out


def present(root):
    base = os.path.join(root, "catalog")
    found = []
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = [d for d in dirnames if d != "__pycache__"]
        for name in filenames:
            if not name.endswith(".py"):
                continue
            full = os.path.join(dirpath, name)
            found.append(os.path.relpath(full, base).replace(os.sep, "/"))
    return sorted(found)


def verify(man, root):
    want = listed(man)
    have = present(root)
    rows = []
    for rel in sorted(want):
        full = os.path.join(root, "catalog", rel.replace("/", os.sep))
        if not os.path.isfile(full):
            rows.append({"file": rel, "status": "missing", "size": 0, "sha256": ""})
            continue
        got = sha(full)
        size = os.path.getsize(full)
        exp = want[rel]
        ok_size = exp.get("size") is None or int(exp.get("size")) == size
        ok_sha = exp.get("sha256") == "" or exp.get("sha256") == got
        rows.append({"file": rel, "status": "ok" if (ok_size and ok_sha) else "mismatch", "size": size, "sha256": got})
    for rel in have:
        if rel not in want:
            full = os.path.join(root, "catalog", rel.replace("/", os.sep))
            rows.append({"file": rel, "status": "extra", "size": os.path.getsize(full), "sha256": sha(full)})
    counts = {"ok": 0, "missing": 0, "mismatch": 0, "extra": 0}
    for r in rows:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    bad = [r for r in rows if r["status"] != "ok"]
    return {"ok": len(bad) == 0 and len(rows) > 0, "rows": rows, "bad": bad, "counts": counts, "checked": len(rows)}


def read_state(path):
    st = {"consecutive": 0, "cycles": 0}
    if os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                got = json.load(f)
            if isinstance(got, dict):
                st = got
        except Exception:
            pass
    return st


def write_state(path, st):
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(json.dumps(st, ensure_ascii=False, indent=2))


def append_line(path, text):
    try:
        with open(path, "a", encoding="utf-8", newline="") as f:
            f.write(text + chr(10))
        return True
    except Exception:
        return False


@flow(name="perpl-catalogguard")
def perpl_catalogguard():
    ts = now_s()
    man = load_manifest(MAN)
    if man is None:
        rec = {"ts": ts, "status": "fail", "code": "no_manifest", "checked": 0,
               "counts": {"ok": 0, "missing": 0, "mismatch": 0, "extra": 0},
               "bad": [], "manifest_version": None}
    else:
        v = verify(man, ROOT)
        rec = {"ts": ts, "status": "ok" if v["ok"] else "fail",
               "code": "ok" if v["ok"] else "catalog_changed", "checked": v["checked"],
               "counts": v["counts"], "bad": v["bad"][:ALARM_LINES], "manifest_version": man.get("version")}
    st = read_state(STF)
    ok = rec["status"] == "ok"
    st["consecutive"] = 0 if ok else int(st.get("consecutive", 0)) + 1
    st["cycles"] = int(st.get("cycles", 0)) + 1
    st["last_ts"] = ts
    st["last_status"] = rec["status"]
    rec["consecutive"] = st["consecutive"]
    rec["cycle"] = st["cycles"]
    append_line(JRN, json.dumps(rec, ensure_ascii=False))
    if not ok:
        head = ts + " code=" + str(rec["code"]) + " checked=" + str(rec["checked"]) + " consecutive=" + str(st["consecutive"])
        lines = [head]
        for b in rec["bad"]:
            lines.append("  " + str(b.get("status")) + " " + str(b.get("file")) + " size=" + str(b.get("size")))
        append_line(ALM, chr(10).join(lines))
    write_state(STF, st)
    print("CG cycle=" + str(st["cycles"]) + " status=" + rec["status"] + " code=" + str(rec["code"]) +
          " checked=" + str(rec["checked"]) + " bad=" + str(len(rec["bad"])) +
          " consecutive=" + str(st["consecutive"]))
    print("RESULT " + ("ok" if ok else "fail"))
    return rec


if __name__ == "__main__":
    perpl_catalogguard()
