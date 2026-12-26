## Context

`store.py` is the leaf module of the `pdata` package; `init_paths.py` imports it. `roots.py` has no `pdata` imports.

## Decisions

- **The rule lives in `store.projects_root()`**; `init_paths.default_projects_root` and `pm.project.projects_root` call it. The duplicated
  environment variable name goes too.
- **The configured path is used as written** (after `~` expansion), not resolved and not checked for existence. `roots.proj_root()`
  returns nothing for a missing folder, and falling back to `~/cc` then would make `pdata init` create projects in a folder the user
  did not name (for example while a synced drive is not mounted). `pm` changes to match in that one case.
- **An empty variable counts as unset**, as `roots.py` treats it.
- **A project found only under `~/cc` stays there.** Releases before 6.6.0 kept `pdata` files there whatever the session root said.
  Switching such a project to a new, empty folder would hide its published data and let a machine without a local database start an
  empty one, a breaking change needing a migration. Looking per project avoids both. Rejected: switching every project and failing
  `ccst doctor` until the user moves the files.
- **The doctor check fails, not warns, while the used folder has no published dump**: the data may then exist only in the other
  folder. It never advises deleting anything or publishing first.

## Not changed

- The session-output index scans the session root only, by its own spec.
- Skills that name `~/cc/<project>` in their text.
- Publishing and `pdata init` still create a missing project folder, including the projects folder itself when it is missing (for
  example a drive that is not mounted). They did so before under `~/cc`; refusing is a separate change.
