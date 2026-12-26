# hooks/last-screenshot Specification

## Purpose
Lets the user point Claude at their newest screenshot by typing `>lss`, and keeps a copy of each
screenshot used this way with the session so that it is not lost.

## Requirements

### Requirement: Resolve the newest screenshot
When a prompt contains the standalone token `>lss`, the `last-screenshot` hook SHALL add the absolute
path and age of the newest png, jpg or jpeg file in the configured screenshot folder to Claude's
context. The hook SHALL exit 0 in every case and SHALL NOT block the prompt.

#### Scenario: Screenshot found
- **WHEN** a prompt contains `>lss` and the screenshot folder holds images
- **THEN** the context names the most recently modified image by its original path

#### Scenario: No token
- **WHEN** a prompt does not contain the token
- **THEN** the hook outputs nothing and copies nothing

#### Scenario: Nothing to resolve
- **WHEN** the screenshot folder is not configured, or holds no image
- **THEN** the context says so and nothing is copied

#### Scenario: Folder cannot be reached
- **WHEN** a configured screenshot folder lies inside a folder the system refuses to search
- **THEN** it is treated as missing: the next configured folder is used, or the context says none is
  configured

#### Scenario: Folder cannot be read
- **WHEN** the screenshot folder exists but the system refuses to read it
- **THEN** the hook exits 0, stderr carries a warning, and the context says the folder could not be read

### Requirement: Keep a copy with the session
In a session whose `CLD_SESSION_DIR` is an absolute path of the form `<project>/cc-sessions/<name>`,
the hook SHALL copy the resolved screenshot to `working/lss-<original file name>` in that folder,
creating `working/` if needed. Where the file system allows it, the copy SHALL keep the modification
time and be readable only by its owner. The context SHALL name the copy as well as the original.

#### Scenario: Name with spaces
- **WHEN** `>lss` resolves `Screenshot 2026-01-02 at 10.00.00.png`
- **THEN** `working/lss-Screenshot 2026-01-02 at 10.00.00.png` exists with the same content and
  modification time, and the context names both paths

#### Scenario: Old screenshot
- **WHEN** the screenshot is older than 10 minutes
- **THEN** it is copied, and the context still asks for confirmation that it is the right one

#### Scenario: Not a session folder
- **WHEN** `CLD_SESSION_DIR` is unset, relative, or not directly inside a `cc-sessions` folder
- **THEN** nothing is copied and the context names only the original

### Requirement: Never overwrite
The hook SHALL NOT replace or change any existing file. It SHALL reuse an existing copy with
identical content, and otherwise SHALL add the first free numeric suffix, starting at 2, before the
file extension.

#### Scenario: Same screenshot again
- **WHEN** `>lss` resolves a screenshot that was already copied
- **THEN** no file is added and the context names the existing copy

#### Scenario: Different file with that name
- **WHEN** `working/lss-shot.png` exists with other content and `>lss` resolves `shot.png`
- **THEN** the existing file is unchanged and the copy is `working/lss-shot-2.png`

#### Scenario: The name is taken by something that cannot be compared
- **WHEN** `working/lss-shot.png` is a folder, a dangling symbolic link or a file that cannot be read
- **THEN** it is left alone and the copy is `working/lss-shot-2.png`

### Requirement: A failed copy does not lose the prompt
If the copy fails, the hook SHALL warn on stderr, SHALL say in the context that no copy was saved,
SHALL still give the original path, and SHALL remove any partial file it created.

#### Scenario: Folder cannot be written
- **WHEN** the copy cannot be created in `working/`
- **THEN** the hook exits 0, stderr carries a warning, and the context gives the original path

#### Scenario: Copy fails part way
- **WHEN** an error occurs after the copy was started
- **THEN** no partial file remains in `working/`

#### Scenario: Copy blocks
- **WHEN** the copy has not finished after 3 seconds, for example because the screenshot is in a cloud
  folder and not downloaded
- **THEN** it is abandoned as failed, and the context still gives the original path before the hook's
  own timeout

#### Scenario: Session folder is gone
- **WHEN** `CLD_SESSION_DIR` names a session folder that no longer exists
- **THEN** the folder is not recreated and the copy is reported as failed
