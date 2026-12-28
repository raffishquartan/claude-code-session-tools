## 1. Behaviour, test first

- [x] 1.1 `install-hooks --apply` and `install-everything --apply` add the check to an existing global commit hook, once, keeping mode and a copy
- [x] 1.2 Links, other languages, files that are not executable, CRLF files, repository hooks and push hooks are reported, not edited
- [x] 1.3 `uninstall-hooks --apply` restores the hook byte for byte
- [x] 1.4 `install-everything --apply` creates a missing global folder and says so
- [x] 1.5 The upgrade line and `ccst doctor`
- [x] 1.6 `CCST_GIT_HOOKS=0` leaves an existing hook alone

## 2. Documentation and release

- [x] 2.1 README: git hooks install step, settings table, errors, uninstalling; command help
- [x] 2.2 CHANGELOG, version 6.14.0 and `uv.lock`
