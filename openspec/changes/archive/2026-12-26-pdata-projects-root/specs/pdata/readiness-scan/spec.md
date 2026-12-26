## MODIFIED Requirements

### Requirement: The scan does not touch the project or any pdata store
`ccst pdata readiness-scan --project NAME` SHALL scan `*.csv` files under the project's directory
(found as `pdata/projects-root` says) and SHALL NOT create, modify or delete
any file under that directory (including the directory itself) or any pdata database. It SHALL
exit 0 whenever the scan ran, whether or not it found anything, and exit 2 with a message on
stderr when `NAME` is invalid or its directory does not exist. (Like every `ccst` verb it may pass
through the standard install-sync check; that is outside this requirement.)

#### Scenario: A project with findings
- **WHEN** the scan runs on a project whose CSVs have blockers
- **THEN** it prints the findings and exits 0, and no file under the project changed

#### Scenario: A project directory that does not exist
- **WHEN** `--project` names a directory that does not exist
- **THEN** it exits 2 with a message on stderr and creates nothing

#### Scenario: A project with no CSV files
- **WHEN** the project exists and contains no CSV
- **THEN** it exits 0 and says explicitly that no CSV files were found, so it cannot be mistaken
  for a clean bill of health
