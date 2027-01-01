## ADDED Requirements

### Requirement: Written paths are read through known variables
With `gate-config` on, the gate SHALL work out a written path from variables that the line sets at its very start to plain text and that appear
afterwards only as `$NAME` or `${NAME}`, and through one `for NAME in` loop over plain words that follows them. It SHALL treat every other
variable as unknown, and every variable when the line holds a command that is not on its list of plain programs.

#### Scenario: known harmless path
- **WHEN** the line is `A=notes; cat > $A/prompt.md` with a heredoc that names `~/.claude/settings.json`
- **THEN** no code is needed

#### Scenario: folder in a variable
- **WHEN** the line is `D=~/.claude; echo {} > $D/settings.json`
- **THEN** a code is needed

#### Scenario: assignment that does not reach the use
- **WHEN** the line is `D=x; unset D; echo {} > "$D.claude/settings.json"`
- **THEN** a code is needed

### Requirement: An unknown written path that could be a gate file needs a code
The gate SHALL ask for a code when a written path is not known and the line names a gate file, when it names a folder that holds one and the path
ends as that file does, or when the path begins with such a folder and could end as the name of a gate file. It SHALL compare paths without regard to case and through links.

#### Scenario: set twice
- **WHEN** the line is `D=notes; D=~/.claude; echo {} > $D/settings.json`
- **THEN** a code is needed

#### Scenario: other files in the folder
- **WHEN** the line is `for n in a b; do echo x > ~/.claude/$n.md; done`
- **THEN** no code is needed

#### Scenario: link
- **WHEN** `lnk` is a link to `~/.claude` and the line writes `lnk/settings.json`
- **THEN** a code is needed
