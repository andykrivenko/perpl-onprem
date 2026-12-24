import datetime
import json
import shutil
import jsonschema
from prefect import flow

SCHEMA = "C:/Perpl_onprem/state/params/schema.json"
BASE = "C:/Perpl_onprem/state/params/baseline.json"

@flow
def perpl_schemapatch():
    ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    with open(SCHEMA, "r", encoding="utf-8") as f:
        raw = f.read()
    ln = raw.splitlines()
    ind = 2
    if len(ln) > 1 and ln[1].startswith("    "):
        ind = 4
    sch = json.loads(raw)
    props = sch.get("properties", {})
    already = "live_updates_2026_12_24" in props
    if not already:
        props["live_updates_2026_12_24"] = {
            "type": "object",
            "properties": {
                "engine_key_source": {"type": "string"},
                "obsolete_paths": {"type": "string"},
                "watchdog_live": {"type": "string"},
                "heartbeat_live": {"type": "string"},
                "inventory_places": {"type": "string"},
            },
            "required": ["engine_key_source", "obsolete_paths", "watchdog_live", "heartbeat_live", "inventory_places"],
            "additionalProperties": False,
        }
        sch["properties"] = props
        out = json.dumps(sch, ensure_ascii=False, indent=ind) + chr(10)
        shutil.copy2(SCHEMA, SCHEMA + ".bak-" + ts)
        with open(SCHEMA, "w", encoding="utf-8", newline=chr(10)) as f:
            f.write(out)
    with open(SCHEMA, "r", encoding="utf-8") as f:
        sch2 = json.load(f)
    with open(BASE, "r", encoding="utf-8") as f:
        doc = json.load(f)
    errs = []
    try:
        jsonschema.validate(doc, sch2)
    except jsonschema.ValidationError as e:
        errs.append(str(e.message)[:200])
    print("ALREADY " + str(already) + " SCHEMA_KEYS " + str(len(sch2.get("properties", {}))))
    print("VALID " + str(len(errs) == 0) + " ERR " + json.dumps(errs, ensure_ascii=True))
    print("MODE " + str(doc.get("limitguard", {}).get("mode")))

if __name__ == "__main__":
    perpl_schemapatch()
