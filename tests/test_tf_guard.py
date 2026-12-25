"""`ccst tf review` and `ccst tf apply`, against a stand-in terraform program."""
from __future__ import annotations

import datetime
import json
import os
import signal
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import pytest

from cc_session_tools.lib.tf_guard import GuardError, Removals, apply_command, is_protected, summarise

# The plan file is a zip holding the JSON that `show -json` prints, and configuration, as a real
# one is. `apply` records what it was given. FAKE_TF picks how it misbehaves.
_FAKE = """#!{python}
import os, sys, pathlib, signal, time, zipfile
args = [a for a in sys.argv[1:] if not a.startswith("-chdir=")]
mode = os.environ.get("FAKE_TF", "")
if args[:2] == ["show", "-json"]:
    if mode == "fails":
        sys.exit("boom")
    print("not json" if mode == "garbage" else zipfile.ZipFile(args[2]).read("plan.json").decode())
elif args[0] == "apply":
    record = pathlib.Path({record!r})
    if mode == "slow":
        got = []
        for name in ("SIGINT", "SIGTERM", "SIGHUP"):
            signal.signal(getattr(signal, name), lambda n, f: got.append(signal.Signals(n).name))
        record.write_text("started")
        time.sleep(2)
        record.write_text(" ".join(got))
    else:
        record.write_text(" ".join(sys.argv[1:-1]) + "\\n")
else:
    sys.exit(2)
"""


def _change(address: str, *actions: str, kind: str | None = None, mode: str = "managed") -> dict[str, object]:
    return {
        "address": address, "type": kind or address.split(".")[-2], "mode": mode,
        "change": {"actions": list(actions)},
    }


def _plan(*changes: dict[str, object]) -> dict[str, object]:
    return {"format_version": "1.2", "planned_values": {}, "resource_changes": list(changes)}


@pytest.fixture
def work(tmp_path: Path) -> Path:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "terraform"
    fake.write_text(_FAKE.format(python=sys.executable, record=str(tmp_path / "applied")))
    fake.chmod(0o755)
    return tmp_path


def _ccst(work: Path, *args: str, extra: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    env = {
        **os.environ, "PATH": f"{work / 'bin'}{os.pathsep}{os.environ['PATH']}",
        "CCST_NO_AUTO_SYNC": "1", "CLAUDECODE": "", **(extra or {}),
    }
    return subprocess.run(
        [sys.executable, "-m", "cc_session_tools.cli.ccst", "tf", *args],
        cwd=work, env=env, capture_output=True, text=True,
    )


def _write(
    work: Path, plan: dict[str, object], name: str = "p.tfplan", config: str = ""
) -> str:
    with zipfile.ZipFile(work / name, "w") as archive:
        # A fixed time, so that the same plan has the same digest.
        for member, text in (("plan.json", json.dumps(plan)), ("tfconfig/m-/main.tf", config)):
            archive.writestr(zipfile.ZipInfo(member), text)
    return name


def _digest(work: Path, name: str = "p.tfplan") -> str:
    import hashlib

    return hashlib.sha256((work / name).read_bytes()).hexdigest()


def test_summary_separates_what_is_removed() -> None:
    summary = summarise(_plan(
        _change("aws_instance.new", "create"),
        _change("aws_instance.same", "no-op"),
        _change("aws_instance.changed", "update"),
        _change("aws_instance.gone", "delete"),
        _change("aws_instance.swapped", "delete", "create"),
        _change("module.a.aws_instance.first_new", "create", "delete"),
        _change("aws_instance.dropped", "forget"),
        _change("aws_instance.abandoned", "create", "forget"),
        {**_change("aws_instance.old", "delete"), "deposed": "0a1b"},
        _change("data.aws_ami.x", "delete", mode="data"),
    ))
    assert summary.destroys == ("aws_instance.gone", "aws_instance.old (deposed 0a1b)")
    assert summary.replaces == ("aws_instance.swapped", "module.a.aws_instance.first_new")
    assert summary.creates == ("aws_instance.abandoned", "aws_instance.new")
    assert summary.updates == ("aws_instance.changed",)
    assert summary.forgets == ("aws_instance.abandoned", "aws_instance.dropped")
    assert summary.protected == ()


@pytest.mark.parametrize(
    "actions", [("delete", "create"), ("delete",), ("forget",), ("create", "forget")]
)
def test_a_protected_resource_cannot_be_removed_any_way(actions: tuple[str, ...]) -> None:
    summary = summarise(_plan(_change("aws_db_instance.x", *actions)))
    assert summary.protected == ("aws_db_instance.x",)


@pytest.mark.parametrize(
    "kind",
    ["aws_db_instance", "aws_rds_cluster", "awscc_rds_db_instance", "aws_s3_bucket", "aws_s3_object",
     "aws_dynamodb_table", "aws_cognito_user_pool", "aws_cognito_identity_pool", "aws_kms_key",
     "aws_elasticache_cluster", "aws_cloudformation_stack", "aws_sqs_queue", "google_project",
     "google_sql_database_instance", "azurerm_resource_group", "azurerm_storage_account",
     "kubernetes_namespace", "random_password"],
)
def test_protected_types(kind: str) -> None:
    assert is_protected(kind)


@pytest.mark.parametrize(
    "kind",
    ["aws_instance", "aws_s3_bucket_policy", "aws_route_table", "aws_security_group_rule",
     "aws_lambda_function", "aws_db_subnet_group", "aws_iam_role_policy_attachment"],
)
def test_routine_types(kind: str) -> None:
    assert not is_protected(kind)


def test_more_types_can_be_added() -> None:
    assert is_protected("my_thing", "my_thing, other") and is_protected("aws_s3_bucket", "")


@pytest.mark.parametrize(
    "plan",
    [
        {}, [], {"format_version": "1.2", "resource_changes": []},
        _plan({"address": "a.b"}),
        _plan(_change("aws_instance.a", "explode")),
        {**_plan(), "errored": True},
        {**_plan(), "applyable": False},
        {**_plan(), "action_invocations": [{"address": "action.x"}]},
        {**_plan(), "deferred_changes": [{}]},
        {**_plan(), "timestamp": "2020-01-01T00:00:00Z"},
        {**_plan(_change("null_resource.a[0]", "create", kind="null_resource")), "configuration": {
            "root_module": {"resources": [
                {"address": "null_resource.a", "provisioners": [{"type": "local-exec"}]}]}}},
    ],
)
def test_a_plan_it_will_not_apply(plan: object) -> None:
    with pytest.raises(GuardError):
        summarise(plan)


def test_review_prints_the_command_to_run(work: Path) -> None:
    address = 'aws_instance.web["a b \'$(id)"]'
    name = _write(work, _plan(_change(address, "delete", kind="aws_instance")))
    result = _ccst(work, "review", name)
    assert result.returncode == 0, result.stderr
    command = apply_command("terraform", None, name, _digest(work), Removals(0, 0, (address,)))
    assert command in result.stdout


def test_review_of_a_protected_plan_prints_no_command(work: Path) -> None:
    name = _write(work, _plan(_change("aws_db_instance.a", "delete")))
    result = _ccst(work, "review", name)
    assert "cannot apply" in result.stdout and "ccst tf apply" not in result.stdout


def _apply(
    work: Path, *flags: str, extra: dict[str, str] | None = None, digest: str = ""
) -> subprocess.CompletedProcess[str]:
    return _ccst(
        work, "apply", "p.tfplan", "--sha256", digest or _digest(work), "--creates", "0",
        "--updates", "0", *flags, extra=extra,
    )


def test_apply_runs_the_reviewed_plan(work: Path) -> None:
    _write(work, _plan(_change("aws_instance.a", "delete")))
    result = _apply(work, "--destroys", "aws_instance.a")
    assert result.returncode == 0, result.stderr
    assert (work / "applied").read_text().startswith("apply\n")


@pytest.mark.parametrize(
    ("plan", "flags", "reason"),
    [
        (_plan(_change("aws_instance.a", "delete")), (), "not named"),
        (_plan(_change("aws_instance.a", "delete", "create")), ("--destroys", "aws_instance.a"), "not named"),
        (_plan(_change("aws_instance.a", "update")), (), "updates"),
        (_plan(), ("--destroys", "aws_instance.a"), "does not do"),
        (_plan(_change("aws_db_instance.a", "delete")), ("--destroys", "aws_db_instance.a"), "protected"),
        (
            _plan(*(_change(f"aws_instance.n{i}", "delete", kind="aws_instance") for i in range(21))),
            tuple(p for i in range(21) for p in ("--destroys", f"aws_instance.n{i}")), "more than 20",
        ),
    ],
)
def test_apply_refuses(work: Path, plan: dict[str, object], flags: tuple[str, ...], reason: str) -> None:
    _write(work, plan)
    result = _apply(work, *flags)
    assert result.returncode == 1 and reason in result.stderr
    assert not (work / "applied").exists()


def test_apply_refuses_a_changed_plan(work: Path) -> None:
    _write(work, _plan())
    digest = _digest(work)
    _write(work, _plan(_change("aws_instance.a", "create")))
    result = _apply(work, digest=digest)
    assert result.returncode == 1 and "changed" in result.stderr
    assert not (work / "applied").exists()


def test_apply_passes_the_folder_on(work: Path) -> None:
    (work / "infra").mkdir()
    name = _write(work, _plan(), "infra/p.tfplan")
    result = _ccst(
        work, "apply", "p.tfplan", "--chdir", "infra", "--sha256", _digest(work, name),
        "--creates", "0", "--updates", "0",
    )
    assert result.returncode == 0, result.stderr
    assert (work / "applied").read_text().startswith("-chdir=infra apply\n")


def test_in_a_session_apply_needs_a_used_code(work: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from hooks.gate_ledger import record_tf_approval

    _write(work, _plan())
    monkeypatch.setenv("XDG_DATA_HOME", str(work / "data"))
    session = {
        "CLAUDECODE": "1", "CLAUDE_CODE_SESSION_ID": "s1",
        "CCST_CONFIRM_8DIGIT_SHELL_ACTIONS": "terraform", "XDG_DATA_HOME": str(work / "data"),
    }
    refused = _apply(work, extra=session)
    assert refused.returncode == 1 and "no code" in refused.stderr
    record_tf_approval("s1", _digest(work), datetime.datetime.now(datetime.timezone.utc).isoformat())
    assert _apply(work, extra=session).returncode == 0
    assert _apply(work, extra=session).returncode == 1


def test_a_missing_plan_is_an_error(work: Path) -> None:
    result = _ccst(work, "review", "nothing.tfplan")
    assert result.returncode == 1 and "nothing.tfplan" in result.stderr


# ---------- found by code review ----------


@pytest.mark.parametrize(
    "kind",
    ["aws_elasticache_replication_group", "aws_mq_broker", "azurerm_postgresql_flexible_server",
     "azurerm_mysql_flexible_server", "azurerm_mssql_managed_instance", "azurerm_log_analytics_workspace",
     "kubernetes_namespace_v1", "kubernetes_stateful_set_v1", "aws_organizations_organization",
     "aws_directory_service_directory", "mongodbatlas_project", "azurerm_servicebus_namespace",
     "azurerm_eventhub", "aws_iam_access_key"],
)
def test_more_protected_types(kind: str) -> None:
    assert is_protected(kind)


@pytest.mark.parametrize(
    "kind",
    ["aws_ecs_cluster_capacity_providers", "aws_sns_topic_subscription", "aws_kms_alias",
     "aws_db_event_subscription", "aws_rds_cluster_endpoint", "google_project_iam_member",
     "google_project_service", "azurerm_private_dns_zone_virtual_network_link"],
)
def test_attachments_are_routine(kind: str) -> None:
    assert not is_protected(kind)


def test_imports_and_moves_are_counted(work: Path) -> None:
    imported = _change("aws_instance.a", "no-op")
    imported["change"] = {"actions": ["no-op"], "importing": {"id": "i-1"}}
    moved = {**_change("aws_instance.b", "no-op"), "previous_address": "aws_instance.old"}
    _write(work, _plan(imported, moved))
    assert "--imports 1 --moves 1" in _ccst(work, "review", "p.tfplan").stdout
    assert _apply(work).returncode == 1
    assert _apply(work, "--imports", "1", "--moves", "1").returncode == 0


def test_a_forgotten_resource_must_be_named(work: Path) -> None:
    _write(work, _plan(_change("aws_instance.a", "forget")))
    assert _apply(work).returncode == 1
    assert _apply(work, "--forgets", "aws_instance.a").returncode == 0


def test_a_removed_block_with_a_provisioner_is_refused(work: Path) -> None:
    config = 'removed {\n  from = terraform_data.dead\n  provisioner "local-exec" {\n    when = destroy\n  }\n}\n'
    _write(work, _plan(_change("terraform_data.dead", "delete")), config=config)
    result = _apply(work, "--destroys", "terraform_data.dead")
    assert result.returncode == 1 and "removed block" in result.stderr


def test_the_review_shows_ids_of_removed_objects_only(work: Path) -> None:
    def with_before(address: str, action: str, value: str) -> dict[str, object]:
        change = _change(address, action)
        change["change"] = {"actions": [action], "before": {"id": value}}
        return change

    _write(work, _plan(
        with_before("aws_instance.gone", "delete", "i-gone"),
        with_before("aws_instance.kept", "update", "i-kept"),
        with_before("random_string.s", "delete", "hunter2"),
    ))
    out = _ccst(work, "review", "p.tfplan").stdout
    assert "i-gone" in out and "i-kept" not in out and "hunter2" not in out


@pytest.mark.parametrize(("mode", "reason"), [("fails", "show failed"), ("garbage", "did not print JSON")])
def test_terraform_show_going_wrong(work: Path, mode: str, reason: str) -> None:
    _write(work, _plan())
    result = _apply(work, extra={"FAKE_TF": mode})
    assert result.returncode == 1 and reason in result.stderr


def test_terraform_not_installed(work: Path) -> None:
    _write(work, _plan())
    result = _apply(work, extra={"PATH": str(work / "nothing")})
    assert result.returncode == 1 and "cannot run terraform" in result.stderr


def test_more_types_from_the_environment(work: Path) -> None:
    _write(work, _plan(_change("aws_instance.a", "delete")))
    result = _apply(work, "--destroys", "aws_instance.a", extra={"CCST_TF_PROTECTED_TYPES": "aws_instance"})
    assert result.returncode == 1 and "protected" in result.stderr


@pytest.mark.parametrize(
    "setting", [{"CCST_ENFORCE_8DIGIT": "warn"}, {"CCST_CONFIRM_8DIGIT_SHELL_ACTIONS": "publish"}]
)
def test_no_record_is_needed_when_the_gate_does_not_enforce(work: Path, setting: dict[str, str]) -> None:
    _write(work, _plan())
    session = {
        "CLAUDECODE": "1", "CLAUDE_CODE_SESSION_ID": "s1", "CCST_CONFIRM_8DIGIT_SHELL_ACTIONS": "terraform",
        "XDG_DATA_HOME": str(work / "data"), **setting,
    }
    assert _apply(work, extra=session).returncode == 0


def test_an_old_approval_has_expired(work: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from hooks.gate_ledger import record_tf_approval

    _write(work, _plan())
    monkeypatch.setenv("XDG_DATA_HOME", str(work / "data"))
    then = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=11)
    record_tf_approval("s1", _digest(work), then.isoformat())
    session = {
        "CLAUDECODE": "1", "CLAUDE_CODE_SESSION_ID": "s1",
        "CCST_CONFIRM_8DIGIT_SHELL_ACTIONS": "terraform", "XDG_DATA_HOME": str(work / "data"),
    }
    assert "no code" in _apply(work, extra=session).stderr


def test_an_apply_is_asked_to_stop_once_and_never_killed(work: Path) -> None:
    _write(work, _plan())
    env = {
        **os.environ, "PATH": f"{work / 'bin'}{os.pathsep}{os.environ['PATH']}",
        "CCST_NO_AUTO_SYNC": "1", "CLAUDECODE": "", "FAKE_TF": "slow",
    }
    child = subprocess.Popen(
        [sys.executable, "-m", "cc_session_tools.cli.ccst", "tf", "apply", "p.tfplan", "--sha256",
         _digest(work), "--creates", "0", "--updates", "0"],
        cwd=work, env=env,
    )
    record = work / "applied"
    deadline = time.monotonic() + 30
    while not record.exists() and time.monotonic() < deadline:
        time.sleep(0.05)
    for signum in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM):
        child.send_signal(signum)
        time.sleep(0.2)
    assert child.wait(timeout=30) == 0
    assert record.read_text() == "SIGINT"
