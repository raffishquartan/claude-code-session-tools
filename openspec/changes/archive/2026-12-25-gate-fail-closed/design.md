## Context

`hooks.confirm_8digit` reads the parent transcript and allows a gated call when the latest user turn is exactly the code offered in
the assistant turn before it, within 30 minutes. Configured exceptions bypass this and are unchanged here.

## Goals / Non-Goals

**Goals:** close the fail-open paths; bind a code to stated actions; stop reuse.
**Non-goals:** gating shell commands or file replacement (later changes); changing anyone's gated list or exceptions.

## Decisions

- **Approval line** `APPROVE <tool> | key=value | ... [#<id>]`. Recipient-like keys come first, then the rest in name order; each
  value is one line cut to 80 characters, so no key is hidden by another. `id` is 12 hex digits of SHA-256 over tool name and input.
- **Human origin.** A user record counts only with `origin.kind == "human"`; a `queued_command` attachment with human origin
  counts too. This rejects prompts made with `claude -p --resume`, which carry no origin.
- **Flush lag:** when no approval is found, re-read for up to 1 second before blocking.
- **Ledger** `~/.local/share/claude/gate.db` (`lib.db.connect`), unique on code and action id. The insert is the replay check.
- **A call approved but then stopped elsewhere has used its approval.**
- **`onFailure: "block"` is set by hook sync**, only while a gated list is configured and enforcement is on, so an installation
  that gates nothing is never locked out. A broken `ccst` on a gating installation blocks every tool call, including for the few
  seconds of a reinstall; recovery is editing `settings.json` from a terminal. Rejected: a matcher, which would silently stop
  gating a configured tool outside it.
- **Telegram** gets a 3 second limit and only the tool name, never input values.
- **Marker exceptions still run gated calls without a code.** They are the deployment's configuration; removing them is separate.
- Parent transcript location is unchanged, so a subagent's gated call is judged by the parent's approval.

## Risks / Trade-offs

- Installers who relied on warn-only get blocks → major version and changelog say so.
- Older Claude Code ignores `onFailure` → documented minimum 2.1.295.
- A process with shell access can edit the ledger or settings → covered by the later shell and config gating change.

## Migration Plan

Release, reinstall, `ccst` syncs hooks. Roll back by setting `CCST_ENFORCE_8DIGIT=warn`.
