---
name: pm-create-project-mirror-skill
description: Create a skill that mirrors data or records from an external system (email, a messaging app, call recordings, a case portal, a shared drive, a ticket tracker) into a project's folders, ccst pdata store and central records. Start it with "create a mirror skill", "mirror <system> into a project", "add a mirror for <system>" or "/pm-create-project-mirror-skill". Checks the existing mirror skills first (extend one rather than add a near-duplicate), fixes the unit of capture, the verdict model and the storage, writes the new skill on the shared template with hard stops, tests it on one real unit read-only, and sets up how it is kept up to date. Do NOT use to run a mirror (use the mirror skill itself) or to design a pdata schema alone (pm-pdata-design-schema).
---

# Create a project mirror skill

A mirror skill copies records from an outside system into a project, read only, with a verdict for every unit before anything is written. This skill produces one for a new source, on the same pattern as the existing ones, so they behave alike and share one reference.

Typical sources are email accounts, case or customer portals, messaging apps (WhatsApp, iMessage, SMS), online forums and discussion boards, call and meeting recordings, shared drives and ticket trackers. Each gets its own mirror skill; sources of the same kind that share one retrieval method can share one. Shared parts (key people, record order, close-out, report renderer) live in `pm-project-mirror-reference`.

## Phases

| # | Phase | Load |
|---|---|---|
| 1 | **Scope.** Which system, which records, which projects, read only or not, who the records are about. Ask the user once for anything missing, in one numbered block. | `references/questions.md` |
| 2 | **Reuse check.** Read the descriptions and phase tables of the existing mirror skills that are installed (they may live in the user's own config repository; if none can be found, say so and continue to phase 3). If the source is another channel of an existing one's records (another mail provider, another chat app), extend that skill instead; otherwise continue. | the existing skills |
| 3 | **Access.** How the source is read: an MCP server, a browser tool, an export file, a local database or an API. Prove one read of one real unit works, read only, and write down what it cannot see. | `references/design.md` section 1 |
| 4 | **Unit and verdict model.** What one unit is (message, day, recording, ticket), its natural key, the verdicts (archive, skip, reject, ask) and the basis quoted for each. | `references/design.md` section 2 |
| 5 | **Storage.** Folder, file-name pattern (the project's CLAUDE.md, else the defaults in `pm-project-mirror-reference/references/file-names.md`), pdata group and its natural key (use `pm-pdata-design-schema`), central records to update. Reuse `correspondence` or `meetings-and-calls` groups when the data fits. | `references/design.md` section 3 |
| 6 | **Write the skill.** Name it `mirror-project-<source>-records`, one `SKILL.md` of 40 to 55 lines with a phase table and hard stops, plus `references/` files loaded per phase. Point to `pm-project-mirror-reference` instead of repeating shared parts. | `references/template.md` |
| 7 | **Test.** Dry-run on one real unit: verdict, capture, the report through the renderer, no write. Then one real write on a scratch project or with the user watching. Add marker-phrase tests for the wording the procedure depends on. | `references/design.md` section 4 |
| 8 | **Keep up to date.** Record how the source can drift and how to notice. Offer a scheduled reminder. | `references/keeping-up-to-date.md` |
| 9 | **Register.** Say where the skill lives and what must change in that repository (skill list, tests, docs). Report the new skill and what was not covered. | `references/template.md` section 3 |

## Hard stops

- **The new skill is read only on the source** unless the user states otherwise for this source. Never send, delete, label or mark anything in the source. The one exception is a mail source's two mirror labels (`pm-project-mirror-reference/references/closeout.md` section 8).
- **A verdict comes before any write** in the new skill, and it says so as a hard stop.
- **Never invent access.** If one real read of one real unit is not proven, stop at phase 3 and report what is missing.
- **No personal details in the new skill's text or tests**: examples use invented names and the placeholder projects (`project-alpha`, `project-bravo`).
- **Do not copy shared text.** Reference `pm-project-mirror-reference` so the mirror skills cannot drift.
- **Do not create a near-duplicate.** Phase 2 must end with the reason a new skill is needed.
- **Never run the new mirror for real** as part of creating it without the user watching the first write.
