"""perpl-db-backup: копия базы хранилища, срок хранения и пароль вне аргументов.

Причина файла: поток копирования появился вместе с прослойкой процессов в пакете
FOK, и его отказы должны быть видны до узла. Проверяется разбор файла настроек,
имя копии, выбор срока хранения, план удаления старых копий и главное правило
безопасности: пароль базы не попадает в аргументы pg_dump, только в окружение
дочернего процесса.
"""
import pytest

pytestmark = pytest.mark.unit


@pytest.fixture
def backup(load_module, stack_root, monkeypatch):
    module = load_module("perpl-db-backup")
    env = stack_root / "releases" / "as-server-src" / "agentsecrets-server-main" / ".env"
    monkeypatch.setattr(module, "ENV_FILE", str(env))
    monkeypatch.setattr(module, "BACKUP_DIR", str(stack_root / "state" / "backups"))
    monkeypatch.setattr(module, "SCHEMA", str(stack_root / "state" / "params" / "schema.json"))
    monkeypatch.setattr(module, "BASELINE", str(stack_root / "state" / "params" / "baseline.json"))
    return module


def test_parse_env_reads_plain_and_quoted_values(backup):
    text = "# комментарий\n\nPOSTGRES_USER=as_user\nPOSTGRES_DB=\"agentsecrets\"\nPOSTGRES_PASSWORD='s3cret'\nмусор\n"
    cfg = backup.parse_env(text)
    assert cfg == {"POSTGRES_USER": "as_user", "POSTGRES_DB": "agentsecrets", "POSTGRES_PASSWORD": "s3cret"}


def test_backup_name_is_the_date_of_the_run(backup):
    import datetime

    assert backup.backup_name(datetime.datetime(2026, 12, 30, 2, 30)) == "as-20261230.dump"


def test_retention_uses_the_default_without_node_parameters(backup):
    assert backup.retention_keep(None, None) == (7, "absent")
    assert backup.retention_keep({}, {}) == (7, "absent")


def test_retention_takes_the_value_from_the_baseline(backup):
    schema = {"properties": {"retention": {"properties": {"db_backup_copies": {
        "type": "integer", "minimum": 1, "maximum": 365}}}}}
    baseline = {"retention": {"db_backup_copies": 14}}
    assert backup.retention_keep(schema, baseline) == (14, "baseline")


def test_retention_rejects_values_outside_the_schema_bounds(backup):
    schema = {"properties": {"retention": {"properties": {"db_backup_copies": {
        "type": "integer", "minimum": 1, "maximum": 365}}}}}
    assert backup.retention_keep(schema, {"retention": {"db_backup_copies": 0}}) == (7, "invalid")
    assert backup.retention_keep(schema, {"retention": {"db_backup_copies": 400}}) == (7, "invalid")
    assert backup.retention_keep(schema, {"retention": {"db_backup_copies": True}}) == (7, "invalid")
    assert backup.retention_keep(schema, {"retention": {"db_backup_copies": "7"}}) == (7, "invalid")


def test_retention_needs_both_schema_and_baseline(backup):
    assert backup.retention_keep(None, {"retention": {"db_backup_copies": 14}}) == (7, "absent")
    assert backup.retention_keep({"properties": {}}, {"retention": {"db_backup_copies": 14}}) == (7, "absent")


def test_prune_plan_keeps_the_newest_copies(backup):
    entries = [("as-20261225.dump", 5.0), ("as-20261228.dump", 8.0),
               ("as-20261226.dump", 6.0), ("as-20261227.dump", 7.0)]
    assert backup.prune_plan(entries, 2) == ["as-20261225.dump", "as-20261226.dump"]
    assert backup.prune_plan(entries, 4) == []
    assert backup.prune_plan(entries, 9) == []


def test_prune_plan_with_zero_removes_everything(backup):
    entries = [("as-20261225.dump", 5.0), ("as-20261226.dump", 6.0)]
    assert backup.prune_plan(entries, 0) == ["as-20261225.dump", "as-20261226.dump"]


def test_dump_command_has_no_password_among_arguments(backup):
    password = "s3cret-value"
    cmd = backup.dump_command("127.0.0.1", "5432", "as_user", "agentsecrets", r"C:\tmp\as.dump")
    assert password not in " ".join(cmd)
    assert "-W" not in cmd
    assert cmd[0] == backup.PG_DUMP
    assert cmd[-1] == r"C:\tmp\as.dump"


def test_child_env_carries_the_password_and_keeps_the_system(backup, monkeypatch):
    monkeypatch.setenv("SystemRoot", r"C:\Windows")
    env = backup._child_env("s3cret-value")
    assert env["PGPASSWORD"] == "s3cret-value"
    assert env["SystemRoot"] == r"C:\Windows"


def test_flow_is_named_after_the_deployment(backup):
    assert backup.perpl_db_backup.name == "perpl-db-backup"


def test_missing_env_file_stops_the_flow(backup, call_flow):
    with pytest.raises(RuntimeError, match="файл .env хранилища не найден"):
        call_flow(backup.perpl_db_backup)


def test_incomplete_env_file_stops_the_flow(backup, call_flow):
    import os

    os.makedirs(os.path.dirname(backup.ENV_FILE), exist_ok=True)
    with open(backup.ENV_FILE, "w", encoding="utf-8") as f:
        f.write("POSTGRES_USER=as_user\nPOSTGRES_DB=agentsecrets\n")
    with pytest.raises(RuntimeError, match="POSTGRES_PASSWORD"):
        call_flow(backup.perpl_db_backup)
