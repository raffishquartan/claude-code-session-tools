## ADDED Requirements

### Requirement: Written paths are read through known variables
With `gate-config` on, the gate SHALL work out a written path from variables that the line sets exactly once to text in the line, or loops
over. It SHALL treat a variable as unknown when the environment already has it, when `read` or similar can fill it, or when the line holds
`eval`, `source` or `.`.

#### Scenario: known harmless path
- **WHEN** the line is `A=notes; cat > $A/prompt.md` with a heredoc that names `~/.claude/settings.json`
- **THEN** no code is needed

#### Scenario: folder in a variable
- **WHEN** the line is `D=~/.claude; echo {} > $D/settings.json`
- **THEN** a code is needed

### Requirement: An unknown written path that could be a gate file needs a code
The gate SHALL ask for a code when a written path is not known and the line names a gate file, or names a folder that holds one and the path
ends as that file does.

#### Scenario: set twice
- **WHEN** the line is `D=notes; D=~/.claude; echo {} > $D/settings.json`
- **THEN** a code is needed
