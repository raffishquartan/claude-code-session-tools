## Context

`_detect_remote_delete` already finds git commands in every command position, follows command
strings and falls back to a text match for unreadable commands.

## Decisions

- **One traversal, two rules.** The traversal takes what differs: the subcommand, the test on its
  arguments, the text match for unreadable commands, and whether unreadable `xargs` input counts.
- **`xargs` does not count for `branch`.** `git branch --merged | xargs git branch -d` is ordinary
  cleanup. Only force flags visible in the command block it. This differs from rule 14, where the
  refspec itself is the danger.
- **Option forms** (checked against git): delete accepts `--d` and longer; force needs `--forc` or
  `--force`, since shorter prefixes also match `--format`. `-u` takes the rest of its cluster.

- **Commands git runs.** Besides the runner subcommands, the value of `--upload-pack`,
  `--receive-pack`, `--exec`, `--to-cmd`, `--cc-cmd` and `clone -u`, and a `config` value starting
  with `!`, are read as commands, for both rules.
- **A variable subcommand** with visible force flags counts.
- **Unreadable commands** are matched with case respected, so `-d` alone is not blocked. A mention
  of a force delete inside such a command is blocked.

## Non-goals

Force deletes git is told to do indirectly: aliases, flags held in a variable, commands held in
environment variables (`GIT_PAGER`, `GIT_SSH_COMMAND`, ...), `xargs` input, scripts and inline
interpreter code, wrappers such as `xcrun`, `git update-ref -d`, and forced rename or copy
(`-M`, `-C`).
