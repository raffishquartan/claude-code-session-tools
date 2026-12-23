# hooks/bash-hard-deny-remote-calls Specification

## Purpose
Which `gh`, `curl`, `wget`, `http` and `xh` commands `bash-hard-deny` refuses because they delete or change something
on a server, however they are written, and what it does not find.

## Requirements

### Requirement: GitHub deletes are found however they are written
The hook SHALL refuse, in every command position it reads, `gh api` with the method DELETE (rule `gh-api-delete`),
`gh release delete`, `rm` and `delete-asset` (rule `gh-release-delete`), `gh repo delete` (rule `gh-repo-delete`),
`gh secret delete` and `remove` (rule `gh-secret-delete`), `gh variable delete` and `remove` (rule
`gh-variable-delete`) and `gh issue delete` (rule `gh-issue-delete`),
with quoting, option clusters, `=` values and `-R` or `--repo` in any place.

#### Scenario: Spellings of a delete
- **WHEN** the command is `gh api -X "DELETE" repos/a/b`, `gh api repos/a/b -iXDELETE`, `gh -R a/b release delete v1` or `M=DELETE; gh api -X $M x`
- **THEN** the command is blocked

#### Scenario: Repository and release asset
- **WHEN** the command is `gh repo delete a/b --yes` or `gh release delete-asset v1 x.zip`
- **THEN** the command is blocked

#### Scenario: Other gh commands
- **WHEN** the command is `gh api repos/a/b`, `gh api -X POST repos/a/b/issues -f title=x`, `gh repo view a/b`, `gh repo delete --help` or `gh pr create --title 'gh repo delete'`
- **THEN** the command is allowed

#### Scenario: Secrets, variables and issues
- **WHEN** the command is `gh secret delete X`, `gh variable remove X` or `gh issue delete 1`
- **THEN** the command is blocked and the message tells the agent to ask the user to run it

#### Scenario: Deletes left allowed
- **WHEN** the command is `gh cache delete 1`, `gh run delete 1`, `gh label delete x` or `gh pr merge 1 --delete-branch`
- **THEN** the command is allowed

### Requirement: Requests that change data are found however they are written
The hook SHALL refuse with rule `curl-mutation` a `curl`, `wget`, `http` or `xh` command whose method is written as
DELETE, POST, PUT or PATCH, and with rule `curl-data` a `curl` command that sends data (`-d`, `--data` and its
variants, `--json`, `-F`, `--form`, `--form-string`, `-T`, `--upload-file`) or a `wget` command with `--post-data` or
`--post-file`. Data sent with `curl -G` in a form the raw-text check does not match SHALL NOT count.

#### Scenario: Method spellings
- **WHEN** the command is `curl -sXDELETE URL`, `curl --request=PUT URL`, `wget --method=DELETE URL` or `http DELETE URL`
- **THEN** the command is blocked with rule `curl-mutation`

#### Scenario: Data spellings
- **WHEN** the command is `curl --json '{}' URL`, `curl -sF a=b URL`, `curl -T f URL`, `curl -da=b URL` or `wget --post-data=x URL`
- **THEN** the command is blocked with rule `curl-data`

#### Scenario: Reads
- **WHEN** the command is `curl -fsSL -o f URL`, `curl -X GET URL`, `curl -H 'X-Mode: DELETE' URL`, `curl -G --data-urlencode=q=x URL`, `wget -qO- URL` or `http GET URL`
- **THEN** the command is allowed

### Requirement: The raw-text checks stay
A command the earlier patterns over the raw text refuse SHALL stay refused, whether or not the hook can parse it.

#### Scenario: Data in a query
- **WHEN** the command is `curl -G -d q=x URL`
- **THEN** the command is still blocked

### Requirement: The limits of these rules are documented
The hook's README section SHALL say that these are not found: `gh` actions other than those above; a method held in a
variable the line does not set to fixed text; `http` and `xh` requests that are a POST only because they send data;
options in a file or setting (`curl -K`, `wget -e`, a `gh` alias); a GraphQL document in a file or in a variable the line does not set to fixed text.

#### Scenario: Unknown method
- **WHEN** the command is `curl -X "$METHOD" URL`
- **THEN** the command is allowed

### Requirement: GraphQL mutations that delete are refused
The hook SHALL refuse with rule `gh-graphql-delete` a `gh api graphql` command whose query, as far as the line spells
it out (a `query` field, input, or text in a substitution), is a mutation that calls a field whose name starts
`delete`. A delete named only in a comment, an argument string, a variable or the operation's name SHALL NOT count.

#### Scenario: Delete mutation
- **WHEN** the command is `gh api graphql -f query='mutation { deleteRef(input: {refId: "R"}) { clientMutationId } }'`
- **THEN** the command is blocked with rule `gh-graphql-delete`

#### Scenario: Delete named in a string or another field
- **WHEN** the query only adds a comment, and `deleteRef(x)` is in a string, a block string or the text of another `-f` or `-F` field
- **THEN** the command is allowed

#### Scenario: Other mutation
- **WHEN** the query is `mutation deleteOld($id: ID!) { closeIssue(input: {issueId: $id}) { clientMutationId } }`
- **THEN** the command is allowed
