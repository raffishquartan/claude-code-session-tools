## Context

Shipped `pm-` skills are single SKILL.md files with optional `references/`. The mirror skills and
`pm-project-mirror-reference` are the model: generic, placeholder-only, pinned by marker-phrase tests,
checked by `tests/test_shipped_skill_references.py`. The source requests describe a hand-written
prompt that must not be read or copied; only the structure (from the ccmsg requests) is used.

## Decisions

- D1 Layout: `SKILL.md` (procedure, under about 200 lines) plus `references/profile.md` (profile shape and the
  ask-once procedure), `references/spin-off-prompts.md` (common block, per-action file, report-back text,
  agent-folder convention) and `references/handover.md` (the fixed note structure). Separate files keep
  SKILL.md short and let each part be pinned alone.
- D2 Mirror skills are found, never named: profile field "sources: channel -> mirror skill", else the project
  CLAUDE.md, else list `~/.claude/skills` entries whose description says they mirror; unmatched channels are
  reported, and `pm-create-project-mirror-skill` is offered.
- D3 Previous orchestration: newest `cc-sessions/` folder whose name contains the word `orchestrat` (or the
  profile's tag pattern: `orch` alone would match unrelated words), date from its `yyyyMMdd` tag prefix or the
  note's date; the handover note lives at `cc-sessions/<tag>/out/handover.md`. The found date is always shown
  in one line; with none or several candidates the user confirms the date. Per week up to 6 weeks, per month beyond.
- D4 Handover note, 8 parts: gap and period covered; decisions taken; decisions still open; actions
  dispatched with report-back status; awaiting replies (who, since when); deadlines changed; threads
  and their state; next date and what the next orchestration must read first.
- D5 Release prep (task, not behaviour): version 5.2.0 is a minor bump (backwards compatible features), per the
  repository's version policy.
- D6 Runbook: one constant `LAST_FORMAT3_INSTALL_COMMAND` in `formats.py` (tag install) plus
  `UNINSTALL_CURRENT_COMMAND` and `UNINSTALL_FORMAT3_COMMAND`; the runbook and the test import or mirror
  them. The tag-installed distribution is named `cc-session-tools` (pyproject at the tag), so the old
  name appears only in the uninstall step. The old tag is never run by tests or by this work.

## Risks

- Heuristic name check misses outside skill names: the skill text is also read by eye.
- A user without the old tag access (private fork) cannot install it: the runbook states the tag is on the
  public repository.

## Review outcomes (chunk 6 review)

- Fixed: auto-sync of the old tool (opt-out exported for the whole window, doctor after), one shared swap subsection, tag
  commit check, recovery row, git prerequisite, stub warning, tests for each, the distribution-name allowance test,
  proposal/spec ADDED-vs-MODIFIED wording, handover location, ambiguity handling, gap grouping, optional
  deadlines group, CHANGELOG gaps, derived skill count.
- Not fixed: the network scenario "tag exists" is a manual check (task 1.4), not a test. The date in the
  CHANGELOG heading stays 2026-12-21 as the coordinator decided. A generic hook for private terms
  stays `scripts/check_pii.py --require-terms`, run on the skill files before the first commit; the marker test adds
  only an outside-skill denylist.
- The heading date on the changelog is fixed now rather than at merge time (decision of the coordinator).
