## 1. Behaviour, test first

- [ ] 1.1 The suite sets `CCST_GIT_HOOKS=0`, so no test writes to a developer's hooks
- [ ] 1.2 `install-everything` adds the hooks unless `CCST_GIT_HOOKS=0`; an unreadable root does not fail it
- [ ] 1.3 The shared folder is handled without a repository root
- [ ] 1.4 The line after an automatic install
- [ ] 1.5 `ccst doctor` check `git:commit-hooks`
- [ ] 1.6 The note after `uninstall-hooks --apply`

## 2. Documentation and release

- [ ] 2.1 README: install steps, what an existing hook needs whatever deploys it, settings, errors, uninstalling
- [ ] 2.2 CLAUDE.md step count, CHANGELOG, version 6.13.0 and `uv.lock`
