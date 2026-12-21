## 1. Limits in list, query, search

- [x] 1.1 Red/green: `--newest N` for list and query (ordering, filters, include-deleted)
- [x] 1.2 Red/green: reject limit/newest below 1 and both together
- [x] 1.3 Red/green: truncation notice for list, query and search, with counts

## 2. Doctor check

- [x] 2.1 Red/green: text scan (one test per flagged and unflagged form)
- [x] 2.2 Red/green: `ccst doctor` check over the listed locations, symlinked skills, unreadable file
- [x] 2.3 Test that bundled skills and README have no findings

## 3. Docs


- [x] 3.1 Red/green: advice in pm-pdata-do-update-project-docs and -update-consuming-skills (marker test)
- [x] 3.2 README (flags, notice, doctor check, what it does not scan) and CHANGELOG `[Unreleased]`
- [x] 3.3 Full checks, sync specs, archive, PII check, commit
