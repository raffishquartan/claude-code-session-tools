## Why

Some users ask Claude to number its replies and every point in them, so that they can answer "2.1.3: yes". Other tools build on the numbers, for
example the names of `>lss` copies. Each such user has to write and maintain that instruction. It changes how every reply looks, so it must not be
added for everyone.

The managed `messaging` section and the `send-session-message` skill also tell sessions to run `ccmsg claim <id>`, which fails: `--uuid` and
`--session` are required. Sessions ran it that way repeatedly.

## What Changes

- A sixth managed section, `reply-format`. It is optional: an install or upgrade without named sections updates it where it is and adds it nowhere.
- An upgrade and `ccst install-everything --apply` ask in a terminal whether to add it. Without a terminal they print one line.
- `ccst doctor` WARNs `claude-md:reply-format` until the user adds the section or declines it. A "no" is a mute of that check and also stops the question.
- The `messaging` section, the message list at session start, the `send-session-message` skill and the orchestration prompts give the whole claim command.

## Capabilities

### New Capabilities

### Modified Capabilities

- `install/claude-md-fragment`: the optional section, how it is offered, and the claim command.

## Impact

`claude_md_install.py`, new `claude_md_offer.py`, `doctor.py`, `install_sync.py`, `ccst.py`, `messaging/service.py`, two skills, README, CHANGELOG. Minor
release (6.17.0). Users see a new WARN until they choose, and the `messaging` block is updated at the upgrade.
