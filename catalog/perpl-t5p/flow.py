import os
from prefect import flow

ROOTS = ["C:/Users/Laptop_2", "C:/Perpl_onprem/state/engine-env"]

@flow
def perpl_t5p():
    n = 0
    for root in ROOTS:
        if not os.path.isdir(root):
            print("NODIR " + root[:30])
            continue
        base_depth = root.rstrip("/").count("/")
        for dp, dn, fns in os.walk(root):
            if dp.count("/") - base_depth > 3:
                dn[:] = []
                continue
            for fn in fns:
                if "opencode" in fn.lower() and fn.endswith((".json", ".jsonc", ".env", ".txt", ".cmd")):
                    n += 1
                    if n <= 8:
                        print("F " + dp[20:60] + "/" + fn[:28])

if __name__ == "__main__":
    perpl_t5p()
