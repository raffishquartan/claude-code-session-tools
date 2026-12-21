# File names for mirrored records

The one place that says how a skill specifies a file-name pattern for correspondence, messaging apps, calls and meetings. Other skills point here and never copy the patterns.

## 1. Precedence

1. The pattern in the project's CLAUDE.md wins. Look for it under the headings that cover file names or correspondence.
2. Otherwise a deviation the mirror skill states for its source.
3. Otherwise the default for the kind in section 3.

A mirror skill states its pattern as "default for <kind>" plus only its deviations, never as a copy of the tokens. If a project's pattern conflicts with a skill's deviation, the project's pattern wins.

## 2. Tokens

| Token | Meaning |
|---|---|
| `<yyyy.MM.dd>` | Date the record was sent, held or started (dotted in file names; prose elsewhere uses ISO). |
| `<HHmm>` | 24-hour local time. When a source gives no time at all (a date-only letter) write `xxxx`. A day-level unit of timestamped messages (one file per day) uses the first message's time. Calls always have a start time, so `xxxx` never applies to them. |
| `<sender>`, `<recipient>` | Display names (for example `Alex`, `Sam`). A group chat's recipient is the project's chosen label for the group, sanitised. |
| `<participants>` | Display names of everyone on a call or meeting, in the order the project uses (by default the user last, see `key-parties.md`), joined by `+` (the project may change this). |
| `<channel>` | The kind of source in lowercase: `email`, `sms`, or the chat app's name. |
| `<purpose>` | A short lowercase phrase for what the call or meeting was about. |
| `<file type>` | The role of a file in a call or meeting: values are listed in `pm-project-layout-reference` section 6. `att` is never a file type. |
| `-att-<n>` | Attachment suffix: appended to the parent file's basename, before the extension, for every kind. `<n>` starts at 1 in source order. The parent is the record file the attachment arrived with: the message file for correspondence, the summary file for a call, else its transcript, else its audio file. |

No token may contain `--` (the calls delimiter) or characters that are illegal in file names. An attachment file is never the message's record or visual record.

## 3. Defaults

default for correspondence (email, letters and other messages, one file per message):

`<yyyy.MM.dd> <HHmm> - <sender> <channel> to <recipient>.<ext>`

A project may use the dash style `<yyyy.MM.dd>-<HHmm>` instead of the space style by saying so in its CLAUDE.md.

default for messaging apps: the correspondence pattern with the app's name as `<channel>`; the unit (one message or one day) is the skill's choice and the time follows the token rules above.

default for calls and meetings (one set of files per call):

`<yyyy.MM.dd>-<HHmm>--<participants>--<purpose>--<file type>.<ext>`

The delimiters differ because a message record names a direction (sender to recipient) while a recording names a group and the role of each file.

Examples: `2026.03.14 0930 - Alex email to Sam.md`, `2026.03.14 0930 - Alex email to Sam-att-1.pdf`, `2026.03.14-1000--Alex+Sam--budget review--summary.md`, `2026.03.14-1000--Alex+Sam--budget review--summary-att-1.pdf`.
