## MODIFIED Requirements

### Requirement: Keep a copy with the session
In a session whose `CLD_SESSION_DIR` is an absolute path of the form `<project>/cc-sessions/<name>`,
the hook SHALL copy the resolved screenshot to `working/<prefix>-<original file name>` in that folder,
creating `working/` if needed. Where the file system allows it, the copy SHALL keep the modification
time and be readable only by its owner. The context SHALL name the copy as well as the original. The
prefix is the one that "Name the copy after the message" gives.

#### Scenario: Name with spaces
- **WHEN** `>lss` resolves `Screenshot 2026-01-02 at 10.00.00.png` in the first message of a session
- **THEN** `working/lss-MESG1-Screenshot 2026-01-02 at 10.00.00.png` exists with the same content and
  modification time, and the context names both paths

#### Scenario: Old screenshot
- **WHEN** the screenshot is older than 10 minutes
- **THEN** it is copied, and the context still asks for confirmation that it is the right one

#### Scenario: Not a session folder
- **WHEN** `CLD_SESSION_DIR` is unset, relative, or not directly inside a `cc-sessions` folder
- **THEN** nothing is copied and the context names only the original

### Requirement: Never overwrite
The hook SHALL NOT replace or change any existing file. It SHALL reuse an existing copy of the same
name with identical content, and otherwise SHALL add the first free numeric suffix, starting at 2,
before the file extension.

#### Scenario: Same screenshot again
- **WHEN** `>lss` resolves a screenshot that was already copied under the same name
- **THEN** no file is added and the context names the existing copy

#### Scenario: Different file with that name
- **WHEN** `working/lss-MESG5-shot.png` exists with other content and `>lss` resolves `shot.png` for message 5
- **THEN** the existing file is unchanged and the copy is `working/lss-MESG5-shot-2.png`

#### Scenario: The name is taken by something that cannot be compared
- **WHEN** the name is taken by a folder, a dangling symbolic link or a file that cannot be read
- **THEN** it is left alone and the copy gets the suffix `-2`

## ADDED Requirements

### Requirement: Name the copy after the message
The prefix SHALL be `lss-MESG<N>`, where N is one more than the highest number in a reply header in the session's transcript, or 1 when
there is no finished reply yet. A reply header is a line of 70 `#` followed by a line that starts with `RESP<number> - `, in the text of an assistant
reply, outside a code block and not from a subagent. When there are finished replies but no header, or the transcript cannot be read within 1 second, the
prefix SHALL be `lss`.

#### Scenario: After numbered replies
- **WHEN** the replies so far are `RESP3` and `RESP4`
- **THEN** the copy's name starts with `lss-MESG5-`

#### Scenario: A quoted header
- **WHEN** a reply shows `RESP9` in a code block and the highest real header is `RESP2`
- **THEN** the copy's name starts with `lss-MESG3-`

#### Scenario: The first reply is still being written
- **WHEN** a message is sent while the session's first reply is unfinished and has no header yet
- **THEN** the copy's name starts with `lss-MESG1-`

#### Scenario: A record of an unknown shape
- **WHEN** the transcript holds an assistant record without the expected fields
- **THEN** it is skipped, the hook exits 0 and the context gives the path

#### Scenario: The same screenshot in two messages
- **WHEN** one screenshot is used in messages 2 and 3
- **THEN** both `lss-MESG2-` and `lss-MESG3-` copies exist

#### Scenario: Replies without headers
- **WHEN** no reply in the session has a header
- **THEN** the copy is `working/lss-<original file name>`
