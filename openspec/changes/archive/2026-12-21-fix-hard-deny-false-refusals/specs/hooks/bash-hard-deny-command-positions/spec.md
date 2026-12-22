## MODIFIED Requirements

### Requirement: Opaque commands block on any delete mention
When a command runs code the hook cannot read - a command word that is dynamic, a glob or a brace expansion; a dynamic `-c`, `eval` or inline-script argument; a shell reading its commands from stdin, a redirect, `-` or `/dev/stdin`; `source`/`.`, `trap`, `ssh`, `su`, `watch`, `script`, `flock`, `parallel`, `awk`, `perl`, `make`, `let`, `[[`; arithmetic; a function definition; a heredoc written as data in the same command as something that runs code; or text the parser cannot read - the hook SHALL NOT apply the scratchpad allowance and SHALL block the command whenever its text, raw or quote-decoded, mentions a delete verb, a `find` delete action, `xargs` or an inline-script delete call. The exact shapes in `hooks/bash-hard-deny-readable-shapes` are the only exceptions: a fixed command variable, which is checked as if written out; a read-only `awk`, which is not opaque; and an out-of-process runner in a read-only line, whose delete-mention search covers only its own words.

The refusal SHALL use rule `delete-opaque` and SHALL name, as trigger identifiers, each kind of construct that made the command opaque, in the order found: `dynamic-command-word`, `dynamic-shell-string`, `dynamic-here-string`, `shell-reads-stdin`, `dynamic-eval`, `dynamic-inline-script`, `opaque-runner:<runner>` (the runner's name as the hook lists it), `arithmetic`, `function-definition`, `data-heredoc-next-to-code`, `nesting-too-deep` or `unparseable`. It SHALL then name the matched delete word as `mention:<word>`, using one fixed identifier per kind of match.

#### Scenario: Heredoc fed to a shell through a substitution
- **WHEN** the command is `bash -c "$(cat <<'EOF'` followed by a line `rm -rf /home/alice/project`, `EOF` and `)"`
- **THEN** the command is blocked

#### Scenario: Script written by a heredoc and then run
- **WHEN** the command writes `rm -rf /home/alice/project` into `s.sh` with `cat <<'EOF' > s.sh` and then runs `bash s.sh`
- **THEN** the command is blocked

#### Scenario: Strings run later or elsewhere
- **WHEN** the command is `trap 'rm -rf /home/alice/project' EXIT`, `ssh host 'rm -rf x'` or `X='rm x'; eval "$X"`
- **THEN** the command is blocked

#### Scenario: Opaque command without a delete
- **WHEN** the command is `echo $((1<<2))`
- **THEN** the command is allowed

#### Scenario: Trigger names the construct
- **WHEN** the command `awk -f prog.awk notes.txt | grep -c unlink` is blocked
- **THEN** the rule is `delete-opaque` and the triggers are `opaque-runner:awk` and `mention:unlink`
