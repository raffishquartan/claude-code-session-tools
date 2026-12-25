# gate-terraform

## Why

`terraform apply` can destroy a running production system, and nothing stops a session running it.
Hooks approve shell commands before any model check, so a permission rule asking for a prompt has no
effect. A code on the raw command would not help either: it would not say what gets destroyed, and
it would not be tied to the plan that was looked at.

## What Changes

- A new shell action kind, `terraform`, in `CCST_CONFIRM_8DIGIT_SHELL_ACTIONS`.
- With it on, `terraform`, `tofu` and `terragrunt` `apply` and `destroy` are refused outright; no
  code unlocks them. `state rm|mv|push` and `workspace delete` need a code.
- `ccst tf review <plan>` shows what a saved plan creates, updates, destroys and replaces, and
  prints the exact apply command.
- `ccst tf apply <plan> --sha256 <digest> [--removes <address>]...` applies only that plan file,
  only if the `--removes` list is exactly what the plan destroys or replaces, and needs a code.
- `ccst tf apply` refuses to destroy or replace resources that hold data or identities (databases,
  buckets, user pools and the like); the list can be extended, not shortened.

## Impact

- `src/hooks/shell_actions.py`, `src/hooks/confirm_8digit.py`, new
  `src/cc_session_tools/lib/tf_guard.py`, `ccst.py`, README, CHANGELOG, version 6.2.0.
