# Orchestration prompt: <project>

This file is the weekly orchestration prompt and profile for `<project>`. A session started with `ccp project:<project>` reads it, then runs the `pm-do-project-weekly-orchestration` skill.

Edit it freely: `ccp init` never overwrites it. A field that still reads `<fill in>` is unanswered: the skill asks for it once and applies the default in brackets. Rules written here add to the skill's standing rules and never override them (for example, nothing is sent outside the project from the orchestration session).

## Reading list

<fill in> (default: the project CLAUDE.md only)

## Sources

<fill in> (default: none; channels are reported as unswept)

List every data source and communication channel the project uses (email, messaging apps, correspondence portals, recordings, calendar, shared drives) and the mirror skill that sweeps each. At the start of every orchestration, before the report, the session runs those mirror skills so the project folder and pdata hold a current copy of every source and communication since the previous orchestration. A channel with no mirror skill is reported as unswept, and the session offers to create one with `pm-create-project-mirror-skill`.

## Tag pattern

<fill in> (default: the word `orchestrat`)

## Standing rules

<fill in> (default: none)

## Time budget

<fill in> (default: ask each session)

## Money budget

<fill in> (default: zero)

## Concurrency cap

<fill in> (default: 3 agents)

## Look-ahead window

<fill in> (default: 30 days)

## Handover location

<fill in> (default: `cc-sessions/<tag>/out/handover.md`)
