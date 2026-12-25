# Design

## Decisions

1. **The code is bound to the plan through the command text.** The apply command carries the plan
   file's digest, the create and update counts and every address destroyed, replaced or forgotten.
   The approval line shows and binds the command. The hook runs no Terraform.
2. **Nothing in that command may be computed**, and nothing may run beside it: it must be exactly
   the form the review prints.
3. **`ccst tf apply` checks everything itself** against a private copy of the plan, and in a session
   spends the gate's record of the used code, so a script cannot call it without one.
4. **Raw apply is refused, not approvable**, including when detection itself fails.
5. **Plans the line could not describe are refused**: action invocations, deferred changes,
   provisioners, unknown actions, more than 20 removals.
6. **Data-bearing types are refused whatever the approval says**, by words in the type name plus a
   list, because a list of names alone lags. `aws_instance` is left unprotected: protecting it
   would refuse routine work. `CCST_TF_PROTECTED_TYPES` adds types.
7. **An apply is never killed** by this command; interrupts are passed to Terraform.
8. **This is a guard against mistakes.** It reads command text, so a program in another language or
   a direct API call can still change infrastructure. The firm guard is read-only cloud
   credentials for sessions; the README says how.

## Not covered

- In-place updates that lose data or weaken protection are counted, not refused.
- The line does not name the workspace or backend; the review shows ids of removed objects.
- Files a plan refers to (a deployment package) are read at apply time.
- Terragrunt applies, HCP Terraform API calls and pipelines that apply after a merge.
