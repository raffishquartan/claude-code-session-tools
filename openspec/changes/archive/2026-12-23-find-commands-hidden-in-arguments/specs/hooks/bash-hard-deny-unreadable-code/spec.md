## MODIFIED Requirements

### Requirement: The limits of the rule are documented
The hook's README section, this specification and the change design SHALL state that these stay
allowed unless the line mentions a delete or a decoder, and why: code read from disk or a remote
host (`make`, `ssh`, an existing script, `source` of an existing file), because the line does not
build it (a script file the line runs is itself searched for deletes, see
`hooks/bash-hard-deny-script-files`); code built inside an interpreter's own program (`subprocess.run(['r'+'m', ...])`,
`getattr(shutil, 'rmt'+'ree')`, a substitution embedded among literal Python code), because an
interpreter can build any string at run time and a hook that reads program text cannot follow that;
delete calls the hook's lists do not name (functions of other packages, `tsx -e` code, Ruby, Perl, R
and Julia script files); a file written through a name held in an environment variable; a write
through a symlink when the cwd cannot be followed; files used by another program in a later Bash
call; shell commands that another program reads from a file or from a pipe the hook cannot read (`sqlite3`,
`ed`, `psql`, `sed`; those spelled out in the line are checked, see `hooks/bash-hard-deny-hidden-commands`);
wrappers, programs and options not on the hook's lists; containers with host mounts.
`git rm`, overwriting and truncating files are outside the hook's scope.

#### Scenario: Disk code stays mention-gated
- **WHEN** the command is `make test` or `ssh host-alpha ls`
- **THEN** the command is allowed
