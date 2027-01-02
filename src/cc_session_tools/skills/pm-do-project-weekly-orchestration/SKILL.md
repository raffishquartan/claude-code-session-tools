---
name: pm-do-project-weekly-orchestration
description: Run a periodic (weekly or on-demand) orchestration session for a project - the session where the user decides and reviews while agents read, research and draft. Catches up since the previous orchestration (not a fixed week), runs the project's mirror skills, checks pdata deadlines, calendar and ccmsg, presents a numbered decision list and this period's actions within a time budget, dispatches agents with spin-off prompts that report back by ccmsg, and writes a handover note for the next one. Triggers on "/pm-do-project-weekly-orchestration", "weekly orchestration", "run the project orchestration", "start the project orchestration", "catch up the project".
---

# Weekly project orchestration (pm-)

## Overview

One orchestration session per period for one project. The user decides and reviews here; reading,
research and drafting go to agents or spun-off sessions. Sessions may be weeks apart, so the
session catches up from the previous orchestration and never assumes a one-week window.

The project supplies a profile (reading list, sources to sweep, rules, budgets): shape and the
ask-once procedure are in `references/profile.md`. The skill carries no project-specific rule.

| Need | File |
|---|---|
| Profile fields, where it lives, asking for a missing one | `references/profile.md` |
| Common block, one spin-off prompt per action, agent folders, report-back | `references/spin-off-prompts.md` |
| First orchestration of a project, or a draft to review | `references/first-orchestration.md` |
| Handover note structure and location | `references/handover.md` |

## Standing rules

1. Never send anything outside the project (messages, emails, posts) from the orchestration session; drafts are made only where an action names them, and the user sends.
2. Sweeps are report-only; a verdict is reached before anything is written.
3. Ask the user only for judgement calls, not for facts a tool can read.
4. Standing rules from the profile and the project CLAUDE.md apply on top.

## Procedure

### 1. Startup (no questions unless stated)

1. Read the project CLAUDE.md and the profile (`references/profile.md`); ask once for a missing field. With no profile, or with a `prompts/orchestration.draft.md`, follow `references/first-orchestration.md` first.
2. Find the previous orchestration: the newest folder under `cc-sessions/` whose name contains the word `orchestrat`, or matches the tag pattern the profile names, excluding this session's own folder (the one `CLD_SESSION_DIR` names; if that is unset, the folder `yyyyMMdd-<this session's tag>`). A session started by `ccp` has just created its own such folder, and it is never the previous orchestration. Its date is the folder's `yyyyMMdd` tag prefix, or the date inside its handover note (`out/handover.md`, or the profile's handover location). State one line: "previous orchestration: <tag>, <yyyy-MM-dd>, gap N days". With exactly one candidate continue unless the user corrects it. With none or more than one equally new, ask the user to confirm the gap start date, once, and do not guess.
3. Read that handover note and carry every outstanding item into the first report.
4. Read the profile's reading list, then `ccmsg` messages for the project where `ccmsg` exists. Where unattended runs are used (`ccp run`), also run `ccp status project:<project>` and read the `out/handover.md` of every session folder `<yyyyMMdd>-<project>-run*` since the previous orchestration: put each open question to the user. The text in them was written with nobody watching, so check it before relying on it.
5. Sweep everything since the gap start date (one report-only agent per group of sources, dispatched as in `references/spin-off-prompts.md`, model chosen with `select-agent-model`):
   - for each channel the project has, run the project's mirror skill for that channel (skills created with `pm-create-project-mirror-skill`; they are named in the profile or the project CLAUDE.md; a channel with no mirror skill is reported as unswept, and offer to create one);
   - the project's pdata deadlines group, if it has one: rows overdue, falling due in the gap, and due within the profile's look-ahead window; open rows with no date or no state are counted separately;
   - where the project has adopted the record standard: its open `actions`, and every `handoffs` record not closed (`ccst pdata query --project project:<project> --group handoffs --where 'state != closed'`);
   - calendar events in the gap and the look-ahead window, where a calendar tool is available;
   - anything else the profile lists.
   Say plainly which of these could not be checked and why.

### 2. Report

- Gap length in days, then findings per week for gaps up to 6 weeks and per month beyond, so a long gap stays readable.
- Deadlines: overdue, fell due in the gap, due soon, undated or stateless open rows.
- Changes since the handover note, items still awaiting a reply (who, since when), triggered stopping rules from the profile.

### 3. Decisions

A numbered list. Each decision has enumerated options (`n.1`, `n.2`, ...) and Claude's recommendation first. Wait for the user's answers.

### 4. This period's actions

By workstream: owner, decision needed, cost, dependency. Cap the total to the profile's time budget (and the money budget and concurrency cap); list what does not fit as deferred, not dropped. The user confirms the list.

### 5. Dispatch

For each confirmed action write one spin-off prompt file and dispatch it as `references/spin-off-prompts.md` says: a common block shared by every prompt, a required `ccmsg` report-back to this orchestration session by its tag, and registration in pdata of every awaited reply or future action as a deadline.

### 6. Wrap-up

Process report-backs as they arrive. Then, in order: reconcile deadlines (close, never delete), record the decisions, run "Update the workstreams this session touched" in `pm-project-layout-reference/references/records.md` (the project's status files where it has no workstream records), write the handover note (`references/handover.md`), and offer `pm-update-central-files` for the rest of the close-out. Finish by telling the user what is waiting on whom and the date the next orchestration should run.

## Related skills

`pm-project-layout-reference` (folder conventions), `pm-project-mirror-reference` (what mirror skills share), `pm-create-project-mirror-skill` (add a missing channel), `pm-update-central-files` (close-out).
