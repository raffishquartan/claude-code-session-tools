# Key parties and channel selectors (per project, pdata)

Each project that tracks people holds two record groups in its own pdata store. The same real party (person, organisation or team) carries the same `party_key` string in every project where they matter; there is no cross-project store (pdata is per-project, and some projects hold restricted material).

## Group names and existing groups (single source of truth)

This section holds the rules for every mirror skill and for `meetings-and-calls.md`; they are not repeated elsewhere.

1. **The group in use.** Every command, query and data-source line in the mirror skills and references that names `key-parties`, `key-party-selectors` or `meetings-and-calls` means the group actually in use for the project: the default name, or the recognised old-name group when one is reused (rule 3). Field names are mapped from `schema show`: `person_key` for `party_key`; `handle` for `selector` and `handle_kind` for `selector_kind` until it is migrated (rule 8); in project-alpha `recording_key` for `recording_id` when that is empty and `relevance_grade` for `relevance`. Never substitute the default name into a command for a project that reuses an old-name group.
2. **Existence check.** A group exists if `ccst pdata schema show --project project:<project> --group <name>` lists at least one `extension` field, or `ccst pdata list --project project:<project> --group <name>` returns at least one row; it is absent only if both fail. `schema show` on a missing group exits 0 and prints the eight base columns only, so the extension test alone misses a group with rows and no extension table (project-alpha `session-log`), and `ccst pdata schema list` omits a group that has an extension table but no rows, so do not use `ccst pdata schema list` for the check. 
3. **Existing-group rule.** Old names are `key-people` (people; `person_key` is the old `party_key`), `person-handles` (selectors) and `meeting-recordings` (calls). If the project has one, reuse it as the group in use. Take field names from `schema show`, add only missing fields after the user confirms (`ccst pdata schema add-field` with the group in use), except `selector` and `selector_kind`, which only the migration adds (rule 8), and change no data. Never rename without a confirmed instruction from the user.
4. **Mixed state.** If an old-name group and its new-name group both exist (for example `key-people` and `key-parties`), ask which to use and write nothing until answered.
5. **Rename warning** (give it whenever the rename is mentioned). It backs up the database and manifest first, which normally takes seconds. Offer it at most once per run and not again after the user declines. `ccst pdata rename-group` is a dry run unless `--write`: run the dry run only after the user asks, and `--write` only on a confirmed instruction.
6. **Create directly under the new name.** If no group exists under any name, propose the default names with the field list in the reference for that group and create them only after the user confirms (follows `pm-pdata-design-schema`: named for what it is, no catch-all, descriptions on every field, ISO dates). Never create under an old name and then rename. There is no create-group verb: a group appears on the first `schema add-field --group <name>`, so use the new name in every command that creates a group.
7. **Existing people data in another form.** Before the first write, look for people data that already exists: records in any other pdata group (excluding any group recognised under the existing-group rule), and the project's files (a people table in CLAUDE.md, a people markdown file, correspondence-party lists). Show what was found and propose migrating it into the group in use for `key-parties` and `key-party-selectors`, mapping fields and merging duplicates by `party_key`. Migration is a separate step the user confirms; it is never done silently, and the source records and files are left unchanged. Until migrated, read pdata first and the files as fallback, and say which was used. Do not seed an empty group from nothing: the first run in a project is when this check happens.
8. **Alias for selector fields.** This rule applies to the selectors group in use, whatever its name (project-bravo's `key-party-selectors` has the new group name and the old fields; any old `person-handles` group has both old). A group whose fields are `handle` and `handle_kind` (an earlier name for `selector` and `selector_kind`) is reused with the field names `schema show` lists. Per row, read `selector` if it is non-empty, else `handle`; likewise `selector_kind` else `handle_kind`; offer to copy rows where only the old pair is filled. Writers write to the pair `schema show` lists: `handle` and `handle_kind` until migrated, `selector` and `selector_kind` only once both pairs exist. Offer the one-time "Selector field migration" below once per run; run it only after the user confirms.

## Group `key-parties` (edit-in-place, one record per person or organisation)

`content` holds the prose profile (role, relationship, notes, where they were first seen). Fields (for a reused old-name group, add only the missing ones to that group), each added with `ccst pdata schema add-field --project project:<project> --group <group in use> --field <name>:TEXT --description "<text>"`:

| Field | Description (use as `--description`) |
|---|---|
| `party_key` | Cross-project identity slug `^[a-z0-9]+(-[a-z0-9]+)*$`; organisations use `org-<slug>`. Same string in every project for the same real person. Natural key within a project. |
| `display_name` | Canonical name to use in new drafts and file names. |
| `entity_type` | person, organisation or team-mailbox. |
| `org_key` | `party_key` of the employing or affiliated organisation, empty if none. |
| `role_title` | Short role, for example "Account Manager". |
| `party_category` | One of: own-legal-team, opposing-side, court-or-authority, school-or-childcare, health-professional, family, witness, adviser, owner (the project's own user), other. |
| `status` | active, inactive or superseded. |
| `status_date` | Date `status` last changed (yyyy-MM-dd). |
| `relevance` | in-scope, out-of-scope or conditional (decides whether a candidate is a relevant correspondent; a party's scope, not the recording A/B/C/N scale). |
| `workstreams` | Workstream tags, `;`-separated. |
| `restricted` | 1 when the record must not leave this project; else 0. |
| `first_seen_date` | Date first identified (yyyy-MM-dd). |
| `source_ref` | File path or record key where first identified. |

No other fields. No phone, email or messaging columns: they are selectors.

## Group `key-party-selectors` (edit-in-place, one record per channel identity)

`content` is a short note (for example "primary contact channel"). Fields:

| Field | Description |
|---|---|
| `party_key` | The `key-parties.party_key` this identity belongs to. |
| `channel` | email, OFW, WhatsApp, SMS, iMessage, phone, letter, CMS-portal, portal, in-person or any (for aliases). |
| `selector` | The address, number, id or name. Emails lower-case; phone numbers E.164. |
| `selector_kind` | address, domain, display-name-alias, folder-id, phone or other. |
| `is_primary` | 1 for the person's primary selector on that channel; else 0. |
| `status` | active or retired. |
| `first_seen_date` | Date first seen (yyyy-MM-dd). |
| `source_ref` | File path or record key where first seen. |

An organisation's domain is a `domain` selector on the organisation's record. Spelling variants of a name are `display-name-alias` selectors.

### Selector field migration (offered once, only after the user confirms)

For a group in use with `handle` and `handle_kind` fields. Old columns cannot be dropped (no `ccst` verb) and stay. Commands, with the group in use:

1. Add the new fields: `ccst pdata schema add-field --project project:<project> --group <group in use> --field selector:TEXT --description "<selector description from the table>"`, and the same for `selector_kind:TEXT`.
2. List rows: `ccst pdata query --project project:<project> --group <group in use> --format json` (note each row's id, version, `handle`, `handle_kind`).
3. For each row where `selector` is empty and `handle` is filled: `ccst pdata update --project project:<project> --id <id> --version <version> --field 'selector=<handle value>' --field 'selector_kind=<handle_kind value>'`. Shell-quote each value in single quotes, escaping an embedded `'` as `'\''`. A value that is literally `null` cannot be copied with `--field` (it is stored as NULL): report that row. Rows to leave alone: skip rows where `selector` equals `handle` and skip rows whose `handle` is empty; list rows where both are set and differ for the user and copy nothing for them. `update` is version-checked; on a version conflict re-read with `ccst pdata get --project project:<project> --id <id>`, skip the row if `selector` is now set, else retry once with the new version, and report a second conflict. Leave `content` untouched (do not pass `--content`).
4. Mark the old fields (idempotent description edit): `ccst pdata schema add-field --project project:<project> --group <group in use> --field handle:<type> --description "DEPRECATED, use selector. <old description>"` and `--field handle_kind:<type> --description "DEPRECATED, use selector_kind. <old description>"`, taking `<type>` and the old description from `schema show` (a different type is rejected).
5. Re-run `schema show` and `query` to confirm every row with a non-empty `handle` has `selector` equal to it (and `selector_kind` equal to `handle_kind`), then add a WORKLOG line.

## Lookup order

1. Exact `selector` match (address, number, folder id) on the channel.
2. `domain` selector match: the sender is a **candidate only**, never relevant by itself.
3. `display-name-alias` match: report as **unsure**; a name alone never identifies a person. A speaker-label name from recording metadata (`speaker_labels`) is typed by the owner and is strong evidence, but it resolves to a person only through this order: a display-name match of this kind, never an identity by itself.
4. No match: the sender is **new**. List them in the report; add records only after the user confirms, then write a WORKLOG line.

Two separate axes. Identification confidence (high, medium, low; recorded in a file's frontmatter) says how sure the evidence is that a participant is who the file says. Person resolution (new, unsure, matched; this lookup order) says whether the participant reaches an existing record. A "stored selector" in a confidence rule means an exact-channel selector (an address, number or id on the channel, or a domain selector for an organisation); a `display-name-alias` match is never a stored selector for confidence and always resolves as unsure. A high-confidence participant can therefore still resolve as unsure or new.

Speaker labels: automatic labels (`Speaker N`, `spk_N`, `Unidentified`) are never names. The owner's own labels are the `display-name-alias` selectors of the `key-parties` record with `party_category = owner`; the user is never proposed as a new person and the user's label is last in file-name participants. If no owner record or selector exists, ask once which label is the user's and, after confirmation, add the owner record if missing, then the alias selector. For a new person from a label, create the `key-parties` row first and the alias selector row second, both only after confirmation.

## Adding or changing a person

Match on `party_key` first (`ccst pdata query --project project:<p> --group <key-parties group in use> --where '<party_key field> = <slug>'`); update (version-checked) instead of adding when a record exists. Add one record to the `key-party-selectors` group in use per new selector, matching on `party_key` plus `selector`. `content` and the fields are never synced automatically: when a field changes, pass matching `--content` if the prose repeats it, or do not repeat it in prose.

## Restricted people and cross-project messages

A record with `restricted = 1` is never copied to another project. A `ccmsg` to another project may carry only the `party_key` and the selectors needed to route a message, never `content`.
