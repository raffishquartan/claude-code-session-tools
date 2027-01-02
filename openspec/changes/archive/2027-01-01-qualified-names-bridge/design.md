## Context

Names are resolved in many places: `pdata.store` looks in the projects folders, `ccmsg` in both session roots, `ccp` in the strict root. The stores, the
seeds of record ids, mutes and messages use the bare name. This release must not change any of them, because 7.0.0 migrates them in one step.

## Decisions

- **One type, resolved at the command line.** `lib/projects.py` has `Ref(kind, name)`, `parse`, `resolve`, `of` and `all_refs`. A command turns its
  argument into a name once, before anything else, and passes on the bare name that the code uses today. So no stored key can change by accident.
  Passing `Ref` through every function belongs to 7.0.0.
- **The qualified form means exactly what the bare name means today for a project**, including that `pdata add` may start a store for a project that has
  no folder yet. Otherwise the line printed for a bare name could name a command that fails.
- **Three refusals are new for records.** A bare name that is only a repo; `project:<name>` when there is only a repo of that name (except for
  `pdata init`, which makes the project's folder on purpose); and `project:<name>` with the wrong upper or lower case. An existing store always stays
  readable, also one that a former version made for a repo's name.
- **Sync never makes a folder for a repo's name.** Such an old store is left out by `pdata sync-check` with exit 0, since it runs every hour
  unattended, and refused by `pdata dump` and `pdata migrate-uuid`. `pdata init --project project:<name>` makes the folder when it really is a project.
- **Exact spelling comes from a folder listing.** `is_dir()` ignores case on some file systems. Names are compared in Unicode form NFC. A bare name
  that the file system accepts in another case still works, and the printed line has the right spelling.
- **`ccst pm status` answers for a repo** ("not adopted", exit 0). Sessions in repos are told to ask it before they record a task. All other record
  commands exit 2 for a repo.
- **`ccmsg` checks the session roots, `pdata` the projects folders.** They can differ, and a message can only reach a session under a session root.
  A root that is set but missing is an error for a name, as it already is for a path: such messages were stored where no session looks.
- **`--to-partition` skips the folder check.** It exists to send where the sender's machine has no such folder.
- **Delivery matches both forms.** Messages are still stored with the bare name. 6.23.0 and older stored `project:alpha` as it was typed, in the
  partition every session reads; a session now takes such a message if the kind is its own.
- **The line for a bare name holds the whole command when it is short.** With a long or multi-line argument only the verb and the changed option are
  shown, so that it stays one line.
- **Tests read the commands from the parsers.** Each argument whose name contains `project`, other than a path option, is run in all forms.

- **Printed advice keeps bare names for now.** Commands shown by hooks, `ccst doctor`, messages, the bundled `CLAUDE.md` section and the `pm-*` skills
  work with the extra line in 6.24.0. They move to qualified names in 6.26.0, before 7.0.0 refuses bare ones.
- **What the review after the build changed.** A link to the repo of the same name is a recipient again; a root that cannot be
  read stops no command on a project that exists, and is never taken for an empty one where a store, a folder or a recipient depends on it;
  the line of `claude-code-usage` says that a bare name counts every folder of that name; `ccmsg deliver` reads the same messages for both forms, so
  `--partition` alone says where else to look. The main specs hold these rules.

## Risks / Trade-offs

- A program that reads stderr together with stdout sees one more line → only for bare names; the qualified form is silent.
- A project folder with `:` in its name can no longer be used for records → `ccst doctor` names it. Synced folders and Windows refuse such names anyway.
- A message to a name that only another machine has is now refused → messages never leave the machine, so nobody could have received it.
