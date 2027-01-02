## Context

Instruction files are prose with commands in them. A wrong edit changes how every later session behaves, so a name that is not certain is listed and
not changed. 7.0.0 needs the same facts as the check; one planner gives them to the check, doctor and later the migration.

## Decisions

- **The only edit is an insertion.** `project:` or `repo:` goes in directly before the name, inside its quotes if it has any. Nothing else in the file is
  parsed back and written out, so the rest stays byte for byte the same, line ends, missing final newline and byte order mark included.
- **Commands are read by a small shell reader, not by patterns.** It knows quotes, line continuations, operators, comments and here-documents. A name
  changes only in a command whose first word is a CCST tool (after `VAR=x`, a prompt sign or a wrapper such as `uv run`), in a code block or between backticks.
  The same command in plain text, in a comment, inside a quoted text or a here-document is listed: it can be a quotation or data.
- **A name that only a repo has changes only where repos are accepted** (`ccmsg`, `claude-code-usage`). For record commands and `ccp` the bare name
  can mean a store without a folder or the start of a longer project name, so `repo:` could turn a command that works into one that fails.
- **No certainty without both roots.** When a root that is set cannot be read, nothing is changed.
- **`ccp` takes one name and nothing else.** With more words after it, it is a sentence and not a command.
- **Which files.** `CLAUDE.md` and `CLAUDE.local.md` directly in the roots, and up to three folders down in each project and repo;
  `.claude/CLAUDE.md`, `prompts/*.md` and `.claude/skills` of each; the user's skills. Others only when named. Folders of evidence, correspondence, meeting notes,
  sessions, dumps and archives are left out, also when a file in them is named or reached through a link.
- **The global `CLAUDE.md` is found by what it is, not by its path alone:** the file, each file it imports, and a copy of one: a file with the same
  content, or one that holds a block that `ccst claude-md` manages. A synced copy in a repository would otherwise be edited and then overwrite the global one.
- **Placeholders are listed, not changed.** `--project <name>` works when the reader fills in a qualified name; doctor does not warn about it.
- **Copies first, then files.** All copies and a list with the hashes before and after are on disk before the first file changes, so a stop half way can be
  undone. `--undo` restores a file only when it still has the text that was written.
- **The check opens a store without making a file.** SQLite makes `-shm` and `-wal` files even for a read-only connection. Without a pending `-wal` the
  file is opened as immutable; with one and its `-shm`, read-only. With a `-wal` alone the store is reported as not checked.
- **Blocking or not.** Stands in the way: a store that is damaged, in an old format, half migrated, has a folder that differs in case, or whose new place is
  taken; too little space; a root that cannot be read; a job or a text whose command will be refused. Only told: a store without a folder, a name in both
  roots, what the migration will change by itself, and names that no folder has, which are often examples.
- **`names` is exempt from the automatic install**, so that the check changes nothing even as the first command after an upgrade.
- **CCST's own texts are tested with the same reader**, plus a check of the strings in the Python code: a name after a project option is a literal
  `project:` or `repo:`, or comes from `projects.project_arg`. Two things had to stay plain: commands for the 3.x version in the UUID migration, and the
  comparison with the default orchestration prompt, which an earlier version wrote with the plain name.

## Risks / Trade-offs

- A machine below 6.24.0 takes `project:alpha` for a new project → the README and the output of the dry run say that shared files may change only when
  every machine has 6.24.0 or later. Nothing can check this here.
- A command in a form the reader does not follow (a program's argument list, a name built from a variable) → listed when it is recognisable; otherwise 7.0.0
  refuses it and prints the right command.
- An indented code block inside a list can be taken for text → listed.
