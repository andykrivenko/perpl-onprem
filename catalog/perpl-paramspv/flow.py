import json
import os

BASE = r"C:\Perpl_onprem\state\params"
with open(os.path.join(BASE, "baseline.json"), "rb") as f:
    b = json.loads(f.read().decode("utf-8-sig"))
with open(os.path.join(BASE, "schema.json"), "rb") as f:
    s = json.loads(f.read().decode("utf-8-sig"))

pv = b.get("parameter_view")
print("BASE_PV|" + json.dumps(pv, ensure_ascii=False)[:900])
print("BASE_DOC|" + json.dumps(b.get("document_params"), ensure_ascii=False)[:400])
spv = (s.get("properties") or {}).get("parameter_view")
print("SCHEMA_PV|" + json.dumps(spv, ensure_ascii=False)[:600])
print("DEFS|" + json.dumps(list((s.get("$defs") or {}).keys()), ensure_ascii=False))
print("REQ_TOP|" + json.dumps(s.get("required"), ensure_ascii=False))
try:
    import jsonschema
    print("JSONSCHEMA=yes " + str(getattr(jsonschema, "__version__", "?")))
except Exception as e:
    print("JSONSCHEMA=no " + str(e))
print("RC 0")
