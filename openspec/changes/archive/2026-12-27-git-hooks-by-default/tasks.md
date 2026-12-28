## 1. Behaviour, test first

- [x] 1.1 The suite sets `CCST_GIT_HOOKS=0`, so no test writes to a developer's hooks
- [x] 1.2 `install-everything` adds the hooks unless `CCST_GIT_HOOKS=0`; an unreadable root does not fail it
- [x] 1.3 The shared folder is handled without a repository root
- [x] 1.4 The line after an automatic install
- [x] 1.5 `ccst doctor` check `git:commit-hooks`
- [x] 1.6 The notes after `uninstall-hooks --apply`, and the text of earlier releases
- [x] 1.7 No missing shared folder is created; the push hook only where the gate covers `publish`; a trial run writes none
- [x] 1.8 A commit goes through without ccst; the refusal says how to turn the check off

## 2. Documentation and release

- [x] 2.1 README: install steps, what an existing hook needs whatever deploys it, settings, errors, uninstalling
- [x] 2.2 CLAUDE.md step count, CHANGELOG, version 6.13.0 and `uv.lock`
