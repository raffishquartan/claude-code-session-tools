## Context

Read verbs are those that return records or schema: `get`, `list`, `query`, `search`, `schema list`,
`schema show`. The last three of `get`/`schema list`/`schema show` lack `--format`.

## Output shapes

`<ext>` stands for the group's registered extension fields, in the order they were added. Times are
Unix epoch integers. Record keys, in order:
`id, record_group, content, file_path, created_at, updated_at, version, deleted_at, <ext>`.

| Verb | stdout |
|---|---|
| `add` | the new record id on one line |
| `get` table (default) | header, dashes and one row (unchanged) |
| `get --format json` | a one-element JSON array of the record, the same shape as `list` |
| `get --format csv` | header row and one row |
| `list`, `query` table | header, dashes, one row per record; `No rows.` when empty |
| `list`, `query` json | JSON array of records; `[]` when empty |
| `list`, `query` csv | header row and one row per record; header only when empty; LF endings; null is an empty cell |
| `search` | unchanged: json (default) array or csv; `--count-only` a number (json) or `count` header and value (csv) |
| `schema list` table | `<group>  rows=N  ext=yes\|no updated=<yyyy-MM-dd HH:mm>\|(never)`; `No record_groups found in project 'demo'.` (unchanged) |
| `schema list` json | array of `{"record_group", "row_count", "max_updated_at", "has_extension_table"}`; `[]` when empty |
| `schema list` csv | header `record_group,row_count,max_updated_at,has_extension_table` (header only when empty); booleans `true`/`false` |
| `schema show` table | `source name type description` columns (unchanged) |
| `schema show` json | array of `{"source", "name", "type", "description", "added_at"}`; base rows have null type, description, added_at |
| `schema show` csv | header `source,name,type,description,added_at` |
| `schema add-field` | `added field 'sender' (TEXT) to 'notes'` |
| `update` | `updated record <id> (version <n>)`; on a version conflict, exit 3 and a diff (`--format json`: `{"current": {...}, "attempted": {...}}`) |
| `delete` | `deleted record <id>`; on a version conflict, exit 3 and a table diff |
| `restore` | `restored record <id>` |

A record not found by `get` prints nothing on stdout, `ccst pdata: record not found: <id>` on stderr
and exits 1, in every format.

## Error texts

All exit 2, on stderr, nothing on stdout, nothing written.

`add`/`update`, group with registered fields:

```
ccst pdata: unregistered field(s) for group 'notes': 'recipient'
registered fields: sender (TEXT), amount (INTEGER)
see: ccst pdata schema show --project demo --group notes
register: ccst pdata schema add-field --project demo --group notes --field NAME:TYPE
```

Group with none: the second line is `registered fields: (none)`. Several unknown names are
comma-separated on the first line, sorted.

A base column passed as `--field` (for example `--field content=x`) cannot be registered, so it gets
one line per such name, after the `see:` line:

```
'content' is a base column, not an extension field: use --content
```

`file_path` says `use --file`; `created_at` says `use --created-at (add only)`; `id`,
`record_group`, `updated_at`, `version`, `deleted_at` say `pdata sets it`. A name `add-field` would
reject (`record_id`, `Sender`, `my-field`) gets
`'my-field' is not a valid field name (lowercase letters, digits and underscores, starting with a letter)`,
and `record_id` gets `'record_id' is reserved by pdata`. The `register:` line is printed last, and only
when at least one unknown name passes `naming.validate_field_name`.

`add` to a group with no record and no extension table (usually a mistyped `--group`) does not
suggest registering, which would create that group for good:

```
ccst pdata: unregistered field(s) for group 'noets': 'sender'
group 'noets' does not exist; existing groups: notes, plain
see: ccst pdata schema list --project demo
```

With no groups at all it says `existing groups: (none)`.

`query --where` on an unknown field (same form as `search --sort` today). The message is built in
`repository.where_sql`, which takes the extension columns as an ordered sequence, with one helper
(`repository.unknown_field_error`) that `search` also uses:

```
ccst pdata: unknown --where field 'zz' for group 'notes'; valid fields: content, created_at, file_path, updated_at, sender, amount
```

## Help texts

Each leaf parser's `epilog` comes from one mapping, `lib/pdata/output_help.py`, keyed by verb
(`"schema show"` for subverbs); the exact strings are in that file, pre-wrapped to 78 columns. The
parsers use a formatter that keeps multi-line text as written and wraps single-line descriptions as
usual, so long descriptions such as `add-field`'s do not become one long line. `search` keeps its
example, with the `Output:` block after it, at the end.

Contents:

- `get`, `list`, `query`: formats, record keys, epoch times; `get` not found exits 1.
- `search`: json or csv records; keys are the record columns plus every searched group's extension
  fields, or `id`, `record_group` and the `--select` fields; `--count-only` prints a number in json
  and a `count` header and value in csv.
- `add`, `update`, `delete`, `restore`, `schema add-field`: the confirmation line.
- `schema list`, `schema show`: formats and keys.
- `readiness-scan`: markdown or json.
- `init`, `reorganize`, `rename-group`: a report for people; with `--write` the last stdout line is
  `SUCCESS` on success. `init` and `reorganize` print an `ERROR:` line when the write fails.
- `migration-notice`: prints the banner or nothing; always exits 0.
- `reconcile-session-output`, `migrate-uuid`, `verify`, `dump`, `rehydrate`, `resolve`,
  `sync-check`: a report for people, not a stable format to parse; use the exit code.

## Decisions

- `get` returns an array, not a bare object, so one parser reads `get`, `list`, `query` and
  `search`. Alternative (object) rejected for that reason.
- The table default of `schema list`/`show` keeps its custom layout: skills and people read it.
- Field errors are built in `service` (which holds project, group and schema) and shared by add and
  update; the CLI only prints `ccst pdata: <message>`.
