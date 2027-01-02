# `meetings-and-calls` group (calls and recorded meetings)

One record per recording per project, edit-in-place (status and relevance get corrected). `content` is a two or three sentence summary of what the call was about for this project.

## Group names and existing groups

Existence check, Existing-group rule, mixed state, rename warning and creation follow `key-parties.md` ("Group names and existing groups"), with `meetings-and-calls` as the default name and `meeting-recordings` as the recognised old name. If both exist, ask which to use and write nothing. Every command in the mirror skills that names `meetings-and-calls` means the group in use.

project-alpha note: its group is `meetings-and-calls` (renamed 2026-12-12), natural key `recording_key` = `recorder:<yyyyMMdd-HHmmss>`, and many rows have `recording_url` but no `recording_id`. The classify records file takes a row's `recording_id`, else its `/recordings/<id>` link, else its `recording_key` as a start key; `relevance_grade` is the relevance field (values A/B/C/P/N; P rows are mapped to `privilege` plus a relevance level only after the user confirms, and P is never written as a relevance value); `duration` is text such as `1h18m59s` where this reference has `duration_min` (parse it, or add `duration_min`); `matter` is pipe-separated where this reference writes `;`; `source` is `recorder` there (keep it, or update its description after confirmation). Fields to add after confirmation: `recording_id`, `participant_keys`, `participant_confidence`, `privilege`, `read_ledger`. Project-alpha's grades were assigned from titles only for most rows (`relevance_basis` says which: title-only rows are provisional, and N or C there can mean "not graded"); they are re-graded when the recording is mirrored. Project-alpha's profile line for B adds "or the user's own engagement". Rename is optional.

## Fields (each with `--description`)

| Field | Description |
|---|---|
| `recording_id` | Dictum recording id (for example `of_...`). Matched before every add. |
| `recorded_start` | Start time, `yyyy-MM-dd HH:mm` UK local. |
| `title` | Short title or topic. |
| `participants` | Participant display names, `;`-separated, the user last. |
| `participant_keys` | `party_key` values of identified participants, `;`-separated (see `key-parties.md`). |
| `participant_confidence` | high, medium or low: how sure the identification is. |
| `duration_min` | Duration in minutes (integer). |
| `matter` | Matter or workstream per the project's values. |
| `relevance` | Recording relevance, one of A, B, C, N: see Relevance scale below (not the key-parties scope field). |
| `privilege` | The project's privilege or sensitivity marker, empty if none; the value names its kind (for example `legal`, `sensitive`). Sensitivity is recorded here, never as a relevance level. |
| `summary_file`, `transcript_file` | Project-relative paths of the mirrored files. |
| `audio_file` | Project-relative path of the mirrored audio file (`--audio.<ext>`), empty if the audio stays in the recording app. |
| `mirror_state` | `audio-only` while only the audio is mirrored (not transcribed, not summarised); NULL once fully mirrored. |
| `recording_url` | Link to the recording. |
| `read_ledger` | Segments read, as `<offsets read>/<segment count>`. |
| `source` | dictum. |

Projects that already have equivalent fields under other names keep them; map rather than duplicate.

## Matching before add

`recording_id`, else `recording_url`, else the project's exact start-time key (project-alpha `recording_key = recorder:<yyyyMMdd-HHmmss>`). Update a match (version-checked, filling `recording_id` and file paths) instead of adding. After writing, `ccst pdata query --project project:<p> --group <group in use> --where '<recording id field> = <id>'` must return exactly one row (`recording_id`).

## Relevance scale

One scale, the same in every project, so queries work across projects:

| Value | Meaning |
|---|---|
| A | Strongest: directly tests a claim or is central to the matter. |
| B | Helpful context. |
| C | Maybe: check the content first, or undecided after the full read. A recording whose relevance cannot be decided is recorded as C and listed for the user to resolve. |
| N | Not relevant, judged after the full read (no workstream or central-file update). |

The project profile may add one line per level saying what it means for its matter; it never changes the letters. Privilege or sensitivity goes in `privilege`, never as a relevance level. A value found elsewhere that is not on the scale (for example P, or the words "high" and "some" in a project's existing summaries) is mapped only after the user confirms; existing files are left unchanged.
