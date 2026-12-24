import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from jsonschema import Draft202012Validator
from prefect import flow

SCHEMA = Path("C:/Perpl_onprem/state/params/schema.json")
BASELINE = Path("C:/Perpl_onprem/state/params/baseline.json")
RECEIPT = Path("C:/Perpl_onprem/state/params/validate-last-run.json")


def canonical(schema):
    text = json.dumps(schema, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def path_of(err):
    return ".".join(str(p) for p in err.path) if err.path else "(корень)"


@flow(name="perpl-params-validate")
def perpl_params_validate_flow():
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    print("SCHEMA_ID " + str(schema.get("$id")))
    print("SCHEMA_SHA256 " + canonical(schema))

    data = json.loads(BASELINE.read_text(encoding="utf-8"))
    errors = [
        {"path": path_of(e), "message": e.message}
        for e in sorted(Draft202012Validator(schema).iter_errors(data), key=path_of)
    ]

    sessions = data.get("sessions", {})
    low = sessions.get("ttl_minutes_min")
    high = sessions.get("ttl_minutes_max")
    if isinstance(low, int) and isinstance(high, int) and low > high:
        errors.append({
            "path": "sessions.ttl_minutes_min",
            "message": "нижняя граница срока сессии больше верхней: " + str(low) + " > " + str(high),
        })

    params = len(data.get("levels", {}))
    ok = not errors
    receipt = {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "schema_id": schema.get("$id"),
        "schema_sha256": canonical(schema),
        "params": params,
        "ok": ok,
        "error_count": len(errors),
        "errors": errors[:50],
    }
    RECEIPT.parent.mkdir(parents=True, exist_ok=True)
    RECEIPT.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")

    if ok:
        print("VALID params=" + str(params) + " errors=0")
        return {"params": params, "errors": 0}

    print("INVALID params=" + str(params) + " errors=" + str(len(errors)))
    for item in errors[:10]:
        print(" - " + item["path"] + ": " + item["message"])
    raise ValueError("параметры не прошли проверку по схеме: " + str(len(errors)))


if __name__ == "__main__":
    perpl_params_validate_flow()
