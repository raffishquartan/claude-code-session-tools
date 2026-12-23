## ADDED Requirements

### Requirement: A leading directory change is followed when reading scripts
When a line starts with `cd DIR &&`, one or more times, with DIR written literally, the hook SHALL read the
script files the line runs from the directory those commands lead to, as well as where it looks without them.

#### Scenario: Script in the folder changed to
- **WHEN** `tools/bad.py` deletes and the command is `cd tools && python3 bad.py`
- **THEN** the command is refused

#### Scenario: Directory not known
- **WHEN** the command is `cd $DIR && python3 bad.py`
- **THEN** the script is looked for only where it would be without the `cd`
