## ADDED Requirements

### Requirement: Other commands that remove a local ref are found
`bash-hard-deny` SHALL block, with rule `git-branch-force-delete`, `git update-ref` with `-d`, `--stdin` or an all-zero
new value, and `git branch` or `git update-ref` that takes arguments from `xargs` and shows no option of its own. It
SHALL apply this rule to literal git commands that inline Python gives to a shell-out call.

#### Scenario: update-ref
- **WHEN** the command is `git update-ref -d refs/heads/x`, `git update-ref --no-deref -d HEAD` or `git update-ref --stdin < f`
- **THEN** the hook blocks it

#### Scenario: Options from xargs
- **WHEN** the command is `echo '-D x' | xargs git branch`
- **THEN** the hook blocks it

#### Scenario: Python
- **WHEN** the command is `python3 -c "import subprocess; subprocess.run(['git', 'branch', '-D', 'x'])"`
- **THEN** the hook blocks it

#### Scenario: Setting a ref and merge-checked cleanup
- **WHEN** the command is `git update-ref refs/heads/x abc123` or `git branch --merged | xargs git branch -d`
- **THEN** the hook does not block it
