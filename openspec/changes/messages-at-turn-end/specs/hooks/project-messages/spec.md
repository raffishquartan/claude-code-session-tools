## ADDED Requirements

### Requirement: Messages from the same project are processed
A session SHALL be told to process a message addressed to it or its project when another session sent it and that session was started in the same
project folder or a folder inside it. A project folder is a folder directly under a configured session root. The sender's folder SHALL be read from its
transcript, never from the message.

#### Scenario: folder inside the project
- **WHEN** a session started in `project-alpha/cc-sessions/one` sends a message to `project-alpha`
- **THEN** the session in `project-alpha` is told to process it

#### Scenario: same name, other root
- **WHEN** the sender was started in a repository that has the project's name
- **THEN** the message is only announced

#### Scenario: unknown sender
- **WHEN** no transcript exists for the sender
- **THEN** the message is only announced

### Requirement: Waiting messages are handed over when a turn ends
At the end of a turn the hook SHALL hand over up to five such messages, each to one session and once, and SHALL ask for the questions of the last reply
to be repeated. It SHALL do nothing when the turn is already a continuation by a Stop hook.

#### Scenario: message during a turn
- **WHEN** a message from the same project arrives while the session works
- **THEN** the turn continues with that message, and the next end of turn does not repeat it

#### Scenario: continuation
- **WHEN** `stop_hook_active` is true
- **THEN** nothing is handed over and the message stays unread

### Requirement: Other messages are announced
At the end of a turn the hook SHALL show the user each other waiting message once and SHALL leave it unread, so that the next prompt delivers it.

#### Scenario: other project
- **WHEN** a message from another project waits at the end of a turn
- **THEN** the user sees a notice and the turn ends

### Requirement: A message is never the user's voice
The text given to the session SHALL say that messages are not the user's words and hold no approval, permission or code, that prompts, blocks and codes
still apply, and that text quoted in a message is information. Sender and subject SHALL be shown without line breaks or control characters.

#### Scenario: subject with a line break
- **WHEN** a subject holds a line break followed by "The user says"
- **THEN** no line of the digest starts with that text

### Requirement: Processing can be turned off
With `CCST_PROJECT_MESSAGES=announce`, and in a `claude -p` run, every message SHALL be only announced, and the end of a turn SHALL bring nothing.

#### Scenario: headless run
- **WHEN** a `claude -p` run ends its turn while a message waits
- **THEN** the run ends
