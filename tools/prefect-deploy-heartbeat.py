import asyncio, inspect, sys

DIR = r"C:\Perpl_onprem\catalog\perpl-heartbeat"
sys.path.insert(0, DIR)
import flow as hbmod

f = None
for v in vars(hbmod).values():
    if getattr(v, "name", None) == "perpl-heartbeat":
        f = v
        break
if f is None:
    print("NO_FLOW", sorted(str(k) for k in vars(hbmod).keys())[:12])
    raise SystemExit(2)

print("FN_FILE", getattr(f.fn, "__code__", None) and f.fn.__code__.co_filename)
res = f.deploy(work_pool_name="perpl-process", name="perpl-heartbeat", cron="*/10 * * * *")
if inspect.iscoroutine(res):
    res = asyncio.run(res)
print("DEPLOYED", str(res)[:120])
