import os
from prefect import flow

ROOT = "C:/Perpl_onprem"

@flow
def perpl_t6a():
    try:
        ents = sorted(os.listdir(ROOT))
    except Exception as e:
        print("ERR " + type(e).__name__)
        return
    for nm in ents:
        p = os.path.join(ROOT, nm)
        if os.path.isfile(p):
            print("F " + nm[:26] + " " + str(os.path.getsize(p)))
            continue
        if not os.path.isdir(p):
            continue
        cnt = 0
        sz = 0
        for dp, dn, fns in os.walk(p):
            for fn in fns:
                try:
                    sz += os.path.getsize(os.path.join(dp, fn))
                    cnt += 1
                except Exception:
                    pass
            if cnt > 40000:
                break
        print("D " + nm[:26] + " n=" + str(cnt) + " mb=" + str(sz // 1048576))
    docs = os.path.join(ROOT, "docs")
    if os.path.isdir(docs):
        hits = [x for x in os.listdir(docs) if "repolist" in x.lower() or "repo" in x.lower()]
        print("RN " + str(len(hits)))
        for x in hits[:6]:
            print("R " + x[:34])

if __name__ == "__main__":
    perpl_t6a()
