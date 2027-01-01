## Context

git reads one global ignore file: the one `core.excludesFile` names, else `$XDG_CONFIG_HOME/git/ignore`, else `~/.config/git/ignore`. Many users keep it in
a dotfiles repository and link to it. It applies in every repository on the machine, also in other people's.

## Decisions

1. **Ask git, outside any repository, and never set `core.excludesFile`.** Setting it would switch off the default file. A setting made for the whole machine
   is not written to: other users share that file.
2. **The block goes at the top of the file.** The last matching line wins in an ignore file, so every line of the user's, `!cc-sessions/` included, keeps its effect.
   Once the block is there it stays where it is, also when the user moves it.
3. **The file is handled as bytes.** Other lines can be in any encoding. The block takes the line ends of the file.
4. **Edited or only old?** The module holds a digest of every block text that a release wrote. A block with another text was edited: it is replaced, and the output says
   so and names the copy. A stored hash would call the block edited on a second machine that shares the file through dotfiles. A test fails when the text
   changes and its digest is not added.
5. **Markers that do not pair up** (one is missing, or there are two blocks): nothing is written, because the extent of the block is unknown. Install and doctor
   say what to delete.
6. **The new file replaces the old one in one step**, with its mode, at the target of a link. A file with several hard links is written in place, or the other
   names would keep the old text. A read-only file is the user's decision and is left alone.
7. **Tracked files** are found with `git ls-files --cached --ignored`, with the ignore file as it will be. A repository that has `!.pdata-db-dump/` is then not named.
8. **`ccd` asks `git check-ignore -v`**, which also reports a rule with `!`. A user who wants `cc-sessions/` in git writes that line, and the note stops.
9. **The step never fails the install.** A failed install is retried and reported at every command, and a file that only the user can repair must not cause that.
   Doctor FAILs instead.
10. **Read again right before the replacement.** Asking git about every project takes seconds, and the user or a dotfiles tool can save the file in that time. The
   update reads the file under a lock, and compares it once more just before the rename; after a change it starts again, at most three times. A save in the
   instant between that comparison and the rename is still lost: no file system offers a replace that depends on the content.
11. **The lock does not wait.** It is the one that the other parts of `ccst` use. The second of two installs says that another one is at work.
12. **"Not checked" is not OK.** A folder in which git gives no answer is named, in install and in doctor. git is asked in English (`LC_ALL=C`), because only its message tells
   "no repository here" from "a broken one".
13. **Names that stay literals.** `.worktrees/` is made by sessions, not by code, so there is no constant to take it from. `cc-sessions` has the constant `SESSIONS_DIR_NAME`, which the
   block and `ccd`, where the folder is made for a session, use; about 25 other places in the source (readers, hooks that run without the package, bundled scripts) still spell it out.
   The name is on disk in every project, so it does not change, and a sweep over them is a change of its own.

## Risks

- `git clean -fdX` deletes ignored files. Without the block `-fd` would have deleted them; with it `-fdX` does. The README says so.
- Search tools that follow git's ignore rules skip these files in a git repository. The README says so.
- A file of the same name in somebody else's repository is hidden from `git status`. Only names that are specific to CCST are in the block, which is why the
  ordinary words (`workstreams/`, `correspondence/`) are not. `.worktrees/` is the exception: it holds whole checkouts, which nobody commits.
