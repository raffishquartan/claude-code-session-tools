# Design

## Context

See proposal.md for motivation. The hook is a short-lived process with a 5 second timeout, run on
every prompt. `ccd`/`ccr` create the session folder and its `working/` before Claude starts.

## Goals / Non-Goals

**Goals:** a copy that cannot destroy an existing file, even with two prompts at once.

**Non-Goals:** pruning copies, a setting to turn copying off, editing ignore files, selecting older
screenshots.

## Decisions

- **Exclusive creation, not check-then-copy.** Each candidate name is opened in exclusive mode; only
  "already exists" leads to a content comparison and then the next suffix. A check followed by
  `shutil.copy2` could overwrite a file created in between, and would write through a symlink.
- **Compare content, not size and time.** A shallow comparison can call different files equal.
- **Modification time only, owner-only permissions.** `shutil.copystat` also copies permissions and
  can fail on Windows-mounted folders under WSL; a screenshot may be private, so 0600 is a safe fixed
  mode.
- **Same session-folder checks as `session_tag.py` and `after_response.py`** (absolute, parent named
  `cc-sessions`). A relative value copies nothing and is not reported here, because those hooks
  already report it.
- **Create `working/` but not its parents.** Recreating a session folder that was moved or deleted
  would leave a stray one; reporting the failure is clearer.
- **Report a failure in the note as well as on stderr.** The user may not see stderr of a hook that
  exits 0.

## Risks / Trade-offs

- [A copy is committed by accident in a repository that does not ignore `cc-sessions/`] → README
  warning with the ignore line; see the proposal.
- [Discussing `>lss` makes a copy] → accepted; identical copies are reused, so this adds at most one
  file per screenshot. Two prompts using the same screenshot at the same instant may add a second,
  suffixed copy; nothing is lost.
- [Reading a cloud-backed screenshot blocks] → the copy is abandoned after 3 seconds with an interval
  timer, as `bash_hard_deny.py` limits its analysis, so the note is emitted within the hook's 5 second
  timeout and the partial file is removed. A read the system will not interrupt can still run into the
  timeout; the next use then gets a suffix.
- [A Windows-mounted folder under WSL ignores permissions] → the copy is as private as the folder.
- [Tests run inside a real session would copy fixtures into it] → tests always set or clear
  `CLD_SESSION_DIR`.
