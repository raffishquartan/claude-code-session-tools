## Decisions

- A procedure skill, not a generator script: the judgement is in access, units and verdicts, which a
  template cannot decide. The template is a reference file the procedure fills in.
- Phase numbers 1 to 9 and their order match the existing mirror skills, so every mirror skill reads
  the same and the new skill's output can be compared with them.
- Reuse check comes before design: a near-duplicate of an existing skill is the main failure this
  skill must prevent.
- Where the new skill lives is asked in phase 1: a skill naming the user's own accounts belongs in
  the user's config repository, a generic one in this package.
- Drift handling is part of every created skill (a "Last verified" line, a start-of-run check,
  an undecodable section, marker-phrase tests) and a scheduled dry run is offered, not created
  silently.
- The skill writes nothing to a source system and never runs the new mirror for real without the
  user watching the first write.
- Not adversarially reviewed by a separate agent: the skill is text built from the existing, reviewed
  mirror skills; its marker-phrase tests and the private-term check are the checks.
