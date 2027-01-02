# cli/phone-setup Specification

## Purpose
Set up approval of 8-digit codes from the phone without editing a file by hand, and without giving a session a way to choose whom the gate believes.

## Requirements

### Requirement: The setup asks, checks, shows and tests
`ccst gate setup-phone` SHALL ask for the address of the service and its public key, accept only an address on this machine and a complete `ssh-ed25519` public key,
and check that the token file is a file of the user's own that is not empty and that nobody else can read. It SHALL then show each variable it sets, write
`~/.claude/settings.json` only after `y` or `yes`, and send a test request. It SHALL say whether an answer with a good signature came.

#### Scenario: Everything right
- **WHEN** the user gives the address and key, says yes, and answers on the phone
- **THEN** the settings name the service, and the exit code is 0

#### Scenario: Key of another kind
- **WHEN** the key starts with `ssh-rsa`, is cut short, or is a private key
- **THEN** it is refused with the reason, and after three tries nothing was changed

#### Scenario: Token file that others can read
- **WHEN** the token file has mode 644
- **THEN** the setup asks before it changes the mode, and stops after a no

#### Scenario: Service down
- **WHEN** nothing answers at the address after the settings were written
- **THEN** the reason and the command for another test are printed, and the exit code is 1

### Requirement: Nothing else changes and nothing private is shown
The setup SHALL leave every other character of the settings file as it is, keep a copy that only the user can read, and write through a link. It SHALL never print
another value of that file, and never print or copy the token. A file that is not understood, or that changed since it was read, SHALL stay as it is.

#### Scenario: Other variables
- **WHEN** the `env` block holds a token of another service
- **THEN** that token is not in the output, and the file still has it at the same place

### Requirement: The test can approve nothing
The test request SHALL have a code, a reference and an identifier that belong to no offer, and its answer SHALL not be stored. Without an answer within five
minutes, or after Ctrl-C, the request SHALL be taken back.

#### Scenario: Approved test
- **WHEN** the user approves the test
- **THEN** `ccst gate log --answers` does not list it

### Requirement: Only the user can run it
The setup SHALL do nothing but say so without a terminal, when `CLAUDECODE` is set, when Claude Code is an ancestor of the process or that cannot be told, in an SSH
session, and when `HOME` is not the home folder of the account. In an SSH session it SHALL say to use a local terminal.

#### Scenario: SSH session
- **WHEN** it runs under `sshd`, also without the variables of SSH
- **THEN** it asks nothing, and says to use a local terminal

#### Scenario: Terminal made by a session
- **WHEN** a session removes `CLAUDECODE` and runs it in a terminal of its own making
- **THEN** it asks nothing and writes nothing

### Requirement: The offer is optional
`ccst upgrade` SHALL offer the setup in a terminal when no service is set, and say that it needs a service of the user's own. Whatever the answer, it SHALL not count as
left to do. After `n` it SHALL not be offered again; `ccst gate setup-phone` SHALL still work.

#### Scenario: Declined
- **WHEN** the user answers `n` and runs `ccst upgrade` again
- **THEN** nothing is asked about the phone, and the exit code does not depend on it
