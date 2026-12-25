"""Read a saved Terraform plan and apply it only as it was reviewed.

``ccst tf review`` prints an apply command holding the plan file's digest, the number of creates and
updates and every address the plan destroys, replaces or stops managing, so that the confirmation
gate's approval line says what is lost. ``ccst tf apply`` checks all of them against the file again
and, in a Claude Code session, that the gate recorded a used code for that file.
"""
from __future__ import annotations

import datetime
import hashlib
import io
import json
import os
import re
import shlex
import signal
import subprocess
import tempfile
import zipfile
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cc_session_tools.lib.confirm_gate_exceptions import SHELL_ACTIONS_ENV_VAR, parse_shell_kinds
from hooks import gate_ledger

TYPES_ENV_VAR = "CCST_TF_PROTECTED_TYPES"

# More removals than this make a line nobody reads.
_MAX_REMOVALS = 20
_MAX_PLAN_AGE = datetime.timedelta(hours=24)
# How long after its code is used an apply may start.
_APPROVAL_WINDOW = datetime.timedelta(minutes=10)

# Losing one of these loses data, identities or everything inside it. A type is protected when the
# words after its provider prefix include one of these...
_DATA_WORDS_RE = re.compile(
    r"(^|_)(db|database|bucket|table|cluster|cache|vault|kms|secret|disk|volume|file_system|"
    r"snapshot|user_pool|identity_pool|resource_group|warehouse|domain|queue|topic|stream|"
    r"log_group|zone|repository|registry|replication_group|broker|directory|namespace|eventhub|"
    r"workspace|postgresql|mysql|mssql|mariadb|organization|project)(_|$)"
)
# ...unless it is a setting attached to such a thing.
_SETTING_RE = re.compile(
    r"(_(policy|rule|association|attachment|configuration|public_access_block|versioning|"
    r"notification|logging|ownership_controls|acl|permission|grant|parameter_group|subnet_group|"
    r"option_group|subscription|alias|endpoint|link|capacity_providers|member|binding|"
    r"project_usage_export_bucket)$)|route_table|^project_service$"
)
_PROTECTED_TYPES = frozenset("""
    aws_ami aws_iam_access_key aws_cloudcontrolapi_resource aws_cloudformation_stack aws_cloudformation_stack_set
    aws_cognito_user aws_eip aws_elasticsearch_domain aws_glacier_vault aws_iam_user
    aws_neptune_graph aws_organizations_account aws_redshiftserverless_namespace aws_s3_object
    aws_ssm_parameter aws_opensearchserverless_collection
    azapi_resource azuread_application azuread_user azurerm_cosmosdb_account azurerm_mssql_server
    azurerm_postgresql_server azurerm_storage_account azurerm_storage_container
    azurerm_storage_share
    google_bigquery_dataset google_filestore_instance google_project google_redis_instance
    google_spanner_instance google_bigtable_instance google_sql_database_instance
    helm_release kubernetes_manifest kubernetes_persistent_volume
    kubernetes_persistent_volume_claim kubernetes_stateful_set
    cloudflare_d1_database mongodbatlas_cluster vault_mount
    random_password random_id tls_private_key
""".split())


class GuardError(Exception):
    """The plan is not one this command will apply; the message says why."""


@dataclass(frozen=True, slots=True)
class PlanSummary:
    """Addresses by what a plan does to them."""

    creates: tuple[str, ...]
    updates: tuple[str, ...]
    destroys: tuple[str, ...]
    replaces: tuple[str, ...]
    forgets: tuple[str, ...]
    imports: tuple[str, ...]
    moves: tuple[str, ...]
    # Those of destroys, replaces and forgets that may not be applied by a session.
    protected: tuple[str, ...]


_EFFECTS: dict[tuple[str, ...], tuple[str, ...]] = {
    ("no-op",): (),
    ("read",): (),
    ("create",): ("creates",),
    ("update",): ("updates",),
    ("delete",): ("destroys",),
    ("delete", "create"): ("replaces",),
    ("create", "delete"): ("replaces",),
    ("forget",): ("forgets",),
    ("forget", "create"): ("forgets", "creates"),
    ("create", "forget"): ("forgets", "creates"),
}
_INDEX_RE = re.compile(r'\[(?:"(?:[^"\\]|\\.)*"|\d+)\]')


def is_protected(kind: str, extra: str | None = None) -> bool:
    """True if a session may not destroy a resource of type *kind*. *extra*: more type names."""
    # `kubernetes_namespace_v1` is `kubernetes_namespace`.
    kind = re.sub(r"_v\d+$", "", kind)
    if kind in _PROTECTED_TYPES or kind in {name.strip() for name in (extra or "").split(",")}:
        return True
    words = kind.partition("_")[2]
    return _DATA_WORDS_RE.search(words) is not None and _SETTING_RE.search(words) is None


def _provisioned(module: Mapping[str, Any], prefix: str = "") -> set[str]:
    """The addresses, without indexes, of resources that run provisioners."""
    found = {prefix + r["address"] for r in module.get("resources", []) if r.get("provisioners")}
    for name, call in module.get("module_calls", {}).items():
        found |= _provisioned(call.get("module", {}), f"{prefix}module.{name}.")
    return found


def _check_whole_plan(plan: object, now: datetime.datetime) -> dict[str, Any]:
    if not isinstance(plan, dict) or not str(plan.get("format_version", "")).startswith("1."):
        raise GuardError("terraform show printed no plan this command can read")
    if "planned_values" not in plan:
        raise GuardError("this is not a saved plan (a state file?)")
    if plan.get("errored") or plan.get("applyable") is False:
        raise GuardError("the plan cannot be applied (it errored or changes nothing)")
    # Changes that are not resource changes, which the approval line could not show.
    for key in ("action_invocations", "deferred_changes", "deferred_action_invocations"):
        if plan.get(key):
            raise GuardError(f"the plan holds {key}; run terraform apply in your own terminal")
    made = plan.get("timestamp")
    if made and now - datetime.datetime.fromisoformat(str(made).replace("Z", "+00:00")) > _MAX_PLAN_AGE:
        raise GuardError(f"the plan is from {made}, more than 24 hours old; make it again")
    return plan


def summarise(plan: object, extra_types: str | None = None, now: datetime.datetime | None = None) -> PlanSummary:
    """The changes in the output of ``terraform show -json``."""
    checked = _check_whole_plan(plan, now or datetime.datetime.now(datetime.timezone.utc))
    provisioned = _provisioned(checked.get("configuration", {}).get("root_module", {}))
    found: dict[str, set[str]] = {
        k: set()
        for k in ("creates", "updates", "destroys", "replaces", "forgets", "imports", "moves", "protected")
    }
    for change in checked.get("resource_changes", []):
        try:
            address, kind, mode = change["address"], change["type"], change["mode"]
            actions = tuple(change["change"]["actions"])
        except (KeyError, TypeError) as error:
            raise GuardError(f"a resource change in the plan is not readable ({error})") from error
        if mode != "managed":
            continue
        if actions not in _EFFECTS:
            raise GuardError(f"{address} has an action this command does not know: {list(actions)}")
        if {"create", "delete"} & set(actions) and _INDEX_RE.sub("", address) in provisioned:
            raise GuardError(f"{address} runs provisioners; run terraform apply in your own terminal")
        # Terraform lists a plain import or move as "no-op".
        if change["change"].get("importing"):
            found["imports"].add(address)
        if change.get("previous_address"):
            found["moves"].add(address)
        shown = f"{address} (deposed {change['deposed']})" if change.get("deposed") else address
        for effect in _EFFECTS[actions]:
            found[effect].add(address if effect == "creates" else shown)
            if effect in ("destroys", "replaces", "forgets") and is_protected(kind, extra_types):
                found["protected"].add(shown)
    return PlanSummary(**{key: tuple(sorted(value)) for key, value in found.items()})


@dataclass(frozen=True, slots=True)
class Removals:
    """What an apply command says it will do."""

    creates: int
    updates: int
    destroys: tuple[str, ...] = ()
    replaces: tuple[str, ...] = ()
    forgets: tuple[str, ...] = ()
    imports: int = 0
    moves: int = 0


def apply_command(program: str, chdir: str | None, plan: str, digest: str, stated: Removals) -> str:
    words = ["ccst", "tf", "apply", plan, "--sha256", digest]
    if chdir:
        words += ["--chdir", chdir]
    if program != "terraform":
        words += ["--program", program]
    words += ["--creates", str(stated.creates), "--updates", str(stated.updates)]
    for flag, count in (("--imports", stated.imports), ("--moves", stated.moves)):
        if count:
            words += [flag, str(count)]
    for flag, addresses in (
        ("--destroys", stated.destroys), ("--replaces", stated.replaces), ("--forgets", stated.forgets)
    ):
        for address in addresses:
            words += [flag, address]
    return shlex.join(words)


def _command(program: str, chdir: str | None, *args: str) -> list[str]:
    return [program, *([f"-chdir={chdir}"] if chdir else []), *args]


def _environment() -> dict[str, str]:
    """The environment Terraform runs in, without the variables that add arguments or providers."""
    return {
        k: v for k, v in os.environ.items()
        if not k.startswith("TF_CLI_ARGS") and k != "TF_REATTACH_PROVIDERS"
    }


def _content(chdir: str | None, plan: str) -> bytes:
    """The plan file's bytes. Terraform reads a relative path from the ``-chdir`` folder."""
    try:
        return (Path(chdir or ".") / plan).read_bytes()
    except OSError as error:
        raise GuardError(f"cannot read the plan file {plan}: {error}") from error


def _show(program: str, chdir: str | None, copy: Path, content: bytes) -> tuple[dict[str, Any], PlanSummary]:
    copy.write_bytes(content)
    try:
        shown = subprocess.run(
            _command(program, chdir, "show", "-json", str(copy)),
            capture_output=True, text=True, env=_environment(),
        )
    except OSError as error:
        raise GuardError(f"cannot run {program}: {error}") from error
    if shown.returncode != 0:
        raise GuardError(f"{program} show failed: {shown.stderr.strip()}")
    try:
        plan = json.loads(shown.stdout)
    except json.JSONDecodeError as error:
        raise GuardError(f"{program} show did not print JSON ({error})") from error
    return plan, summarise(plan, os.environ.get(TYPES_ENV_VAR))


_REMOVED_RE = re.compile(r'^\s*removed\s*\{|"removed"\s*:', re.MULTILINE)
_PROVISIONER_RE = re.compile(r'\bprovisioner\s+"|"provisioner"\s*:')


def _refuse_removed_provisioners(content: bytes) -> None:
    """``show -json`` leaves ``removed`` blocks out, with the commands they run on destroy, so
    look in the configuration the plan file carries."""
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            texts = [
                archive.read(name).decode(errors="replace")
                for name in archive.namelist() if name.endswith((".tf", ".tf.json", ".tofu"))
            ]
    except (zipfile.BadZipFile, OSError) as error:
        raise GuardError(f"cannot read the configuration in the plan file ({error})") from error
    if any(_REMOVED_RE.search(t) and _PROVISIONER_RE.search(t) for t in texts):
        raise GuardError(
            "a removed block has a provisioner the review cannot show; "
            "run terraform apply in your own terminal"
        )


def _refuse_unappliable(summary: PlanSummary) -> None:
    if summary.protected:
        raise GuardError(
            f"the plan removes protected resources: {', '.join(summary.protected)}. "
            "Run terraform apply in your own terminal."
        )
    removed = len(summary.destroys) + len(summary.replaces) + len(summary.forgets)
    if removed > _MAX_REMOVALS:
        raise GuardError(
            f"the plan removes {removed} resources, more than {_MAX_REMOVALS}. "
            "Run terraform apply in your own terminal."
        )


def _identity(plan: Mapping[str, Any]) -> dict[str, str]:
    """The id or name of each removed object, which often names its environment. No other value:
    plans hold secrets."""
    found: dict[str, str] = {}
    for change in plan.get("resource_changes", []):
        detail = change.get("change", {})
        if not {"delete", "forget"} & set(detail.get("actions", [])) or change.get("type", "").startswith("random_"):
            continue
        before = detail.get("before") or {}
        sensitive = detail.get("before_sensitive") or {}
        for key in ("arn", "id", "name"):
            value = before.get(key)
            if isinstance(value, str) and not (isinstance(sensitive, dict) and sensitive.get(key)):
                found[change["address"]] = value
                break
    return found


def review(program: str, chdir: str | None, plan: str) -> str:
    content = _content(chdir, plan)
    with tempfile.TemporaryDirectory() as folder:
        shown, summary = _show(program, chdir, Path(folder, "plan.tfplan"), content)
    ids = _identity(shown)
    lines = [f"plan made: {shown.get('timestamp', 'unknown')}"]
    for title, addresses in (
        ("create", summary.creates), ("update in place", summary.updates),
        ("DESTROY", summary.destroys), ("REPLACE", summary.replaces),
        ("stop managing", summary.forgets), ("import", summary.imports), ("move", summary.moves),
    ):
        lines.append(f"{title}: {len(addresses)}")
        lines += [f"  {a}" + (f"  [{ids[a]}]" if a in ids else "") for a in addresses]
    try:
        _refuse_unappliable(summary)
        _refuse_removed_provisioners(content)
    except GuardError as error:
        lines.append(f"Claude sessions cannot apply this plan: {error}")
        return "\n".join(lines)
    stated = Removals(
        len(summary.creates), len(summary.updates), summary.destroys, summary.replaces, summary.forgets,
        len(summary.imports), len(summary.moves),
    )
    lines += [
        "To apply it, run this on its own (in the background if it may take over two minutes):",
        apply_command(program, chdir, plan, hashlib.sha256(content).hexdigest(), stated),
    ]
    return "\n".join(lines)


def _require_approval(digest: str) -> None:
    """In a Claude Code session with the ``terraform`` kind on, spend the gate's record of the
    used code. Outside one, the person at the terminal is the approval."""
    env = os.environ
    if not env.get("CLAUDECODE") or "terraform" not in parse_shell_kinds(env.get(SHELL_ACTIONS_ENV_VAR)).kinds:
        return
    if env.get("CCST_ENFORCE_8DIGIT", "block").strip().lower() == "warn":
        return
    since = datetime.datetime.now(datetime.timezone.utc) - _APPROVAL_WINDOW
    if not gate_ledger.take_tf_approval(env.get("CLAUDE_CODE_SESSION_ID", ""), digest, since.isoformat()):
        raise GuardError(
            "no code has been used for this plan. Run the ccst tf apply command as a command of "
            "its own so the confirmation gate can ask for one."
        )


def _run_to_the_end(command: list[str]) -> int:
    """Run *command*, never killing it: a killed apply leaves resources unrecorded and the
    state locked."""
    child = subprocess.Popen(command, env=_environment(), start_new_session=True)
    asked = False

    def stop(_signum: int, _frame: object) -> None:
        # One SIGINT asks Terraform to stop cleanly. It dies on SIGHUP, and exits at once on a
        # second interrupt, so neither is passed on.
        nonlocal asked
        if not asked:
            asked = True
            child.send_signal(signal.SIGINT)

    signals = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
    previous = {s: signal.signal(s, stop) for s in signals}
    try:
        return child.wait()
    finally:
        for s, handler in previous.items():
            signal.signal(s, handler)


def apply(program: str, chdir: str | None, plan: str, digest: str, stated: Removals) -> int:
    """Apply a private copy of *plan* if it is what was reviewed. Returns terraform's exit code."""
    content = _content(chdir, plan)
    if hashlib.sha256(content).hexdigest() != digest:
        raise GuardError(f"{plan} has changed since it was reviewed; run ccst tf review again")
    with tempfile.TemporaryDirectory() as folder:
        copy = Path(folder, "plan.tfplan")
        _, summary = _show(program, chdir, copy, content)
        _refuse_unappliable(summary)
        _refuse_removed_provisioners(content)
        checks = (
            ("--destroys", summary.destroys, stated.destroys),
            ("--replaces", summary.replaces, stated.replaces),
            ("--forgets", summary.forgets, stated.forgets),
        )
        for flag, actual, said in checks:
            if unnamed := sorted(set(actual) - set(said)):
                raise GuardError(f"the plan has addresses not named by {flag}: {', '.join(unnamed)}")
        for flag, actual, said in checks:
            if extra := sorted(set(said) - set(actual)):
                raise GuardError(f"the plan does not do what {flag} says for: {', '.join(extra)}")
        counts = (len(summary.creates), len(summary.updates))
        if counts != (stated.creates, stated.updates):
            raise GuardError(f"the plan has {counts[0]} creates and {counts[1]} updates")
        moved = (len(summary.imports), len(summary.moves))
        if moved != (stated.imports, stated.moves):
            raise GuardError(f"the plan has {moved[0]} imports and {moved[1]} moves")
        _require_approval(digest)
        return _run_to_the_end(_command(program, chdir, "apply", str(copy)))
