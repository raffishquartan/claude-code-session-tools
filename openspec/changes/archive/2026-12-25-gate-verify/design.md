## Decisions

- **The installed hook is run as a subprocess** in a throwaway home, so the check covers what Claude Code would run. Rejected:
  importing the gate, which would pass while the installed one differed.
- **Every marker a rule names is fresh** during the check: the agent can create markers, so a marker-only exception means no code is
  needed.
- **The list is the owner's file**, not part of this public package.
- **User settings only** for the environment; project settings are only checked for keys that change the gate. Managed settings are
  not read.
