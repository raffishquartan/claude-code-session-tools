## Context

`confirm-8digit` is registered for every tool and already blocks with exit 2, which overrides
another hook's allow. `bash-hard-deny` already parses a command into the programs it really runs,
through wrappers, nested shells, `eval`, `xargs` and `find -exec`.

## Decisions

1. **Reuse that scanner.** It records each program and its arguments; a new module classifies
   them. A second parser would disagree with the first on exactly the awkward cases.
2. **Kinds, not commands, are configured.** Command tables are generic and public; which kinds an
   installation gates is its own choice. An unknown kind name turns every kind on, so a typing
   error cannot open the gate, and doctor reports it.
3. **Unreadable means gated, narrowly.** If the command cannot be read and its text mentions a
   push or merge, it counts as `publish`. A push whose destination cannot be worked out (dynamic
   word, detached head, matching or configured refspecs, a folder the gate cannot follow) counts
   as `publish`.
4. **All pull request merges and all releases are gated.** Finding a merge's base branch needs a
   network call inside a hook; merges are rare.
5. **A code binds the command and the folder**, not the tool's description or timeout.
6. **Configured exceptions do not apply to shell actions.** They are keyed on tool names and
   fields and were never written with a command in mind.
7. **Shell script files run by the command are read**, up to three deep; one too large to read
   counts as `publish`, and the approval binds each script's content.
8. **The push hook trusts the ledger for a short window** (30 minutes, same session and repository). It is a
   backstop for pushes made by scripts, not a second proof. Outside a Claude Code session it does
   nothing. Installing it into git is left to the installer: global git hook settings are personal
   configuration.

9. **After review of the proposal.** A checkout, switch or tag earlier in the same line is taken
   into account; `Monitor` is read like `Bash`; a fault in detection asks for a code instead of
   blocking outright; the push hook is bound to the repository, not only the session.
10. **Left as they are.** A code can be spent on a command another hook then refuses (skipping the
    gate there would open it where that hook is absent). `uv run ccst` from a checkout can sync
    hooks without being asked about. `terraform` is handled by a later change. Nothing checks that
    the push hook is installed, because repositories may set their own hooks folder.

## Risks / Trade-offs

- False positives cost one code. False negatives are possible for programs the tables do not
  name; the README says so.
- A push by a session is only asked about if the command text shows it, or git runs the push hook.
