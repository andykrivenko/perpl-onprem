"""Perpl_onprem: Prefect-native schedules for stack modules.

One long-running process serves module flows with cron schedules, so the stack
does not depend on Windows Task Scheduler or on administrator rights.
Started and kept alive by tools/watchdog.ps1.
"""
import importlib.util
import os
import sys
from datetime import datetime

from prefect import serve
from prefect.flows import Flow

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# name, relative flow path, cron
SCHEDULES = [
    ("perpl-public-probe", "catalog\\perpl-public-probe\\flow.py", "*/15 * * * *"),
    ("cred-scan", "catalog\\cred-scan\\flow.py", "30 3 * * *"),
]


def log(msg):
    print(datetime.now().strftime("%Y-%m-%dT%H:%M:%S") + " " + msg, flush=True)


def load_flow(name, relpath):
    path = os.path.join(ROOT, relpath)
    if not os.path.exists(path):
        raise FileNotFoundError(path)
    modname = "perpl_sched_" + name.replace("-", "_")
    spec = importlib.util.spec_from_file_location(modname, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[modname] = mod
    spec.loader.exec_module(mod)
    flows = [v for v in vars(mod).values() if isinstance(v, Flow)]
    for f in flows:
        if f.name == name:
            return f
    if len(flows) == 1:
        return flows[0]
    raise RuntimeError("flow %s not found in %s (found %s)" % (name, path, len(flows)))


def build():
    deployments = []
    for name, relpath, cron in SCHEDULES:
        flow = load_flow(name, relpath)
        log("SCHEDULE %s cron=%s flow=%s" % (name, cron, flow.name))
        deployments.append(flow.to_deployment(name=name, cron=cron))
    return deployments


def main():
    if "--check" in sys.argv:
        deps = build()
        log("CHECK OK deployments=%d" % len(deps))
        return 0
    deps = build()
    log("SERVE start deployments=%d" % len(deps))
    serve(*deps)
    return 0


if __name__ == "__main__":
    sys.exit(main())
