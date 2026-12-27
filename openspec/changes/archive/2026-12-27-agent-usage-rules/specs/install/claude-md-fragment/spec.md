## ADDED Requirements

### Requirement: The fragment documents when and how to dispatch agents
The `agents` section SHALL say when to dispatch a subagent and when to work inline, when to run one in the foreground or in
the background, and that by default at most 3 long-running agents run at once. It SHALL say that these rules apply with or
without a session directory. It SHALL address any installer, naming no person and no skill that this package does not ship, and SHALL NOT claim that a hook enforces the
limit.

#### Scenario: More than 3 long-running agents are wanted
- **WHEN** a session following the section has more than 3 long-running agents to run
- **THEN** the section tells it to start 3 in the background, tell the user how to lift the limit, and dispatch the next as each finishes

#### Scenario: The user lifts the limit
- **WHEN** the user says "run all at once" or "no throttle"
- **THEN** the section says that this covers that request only, and "no throttle for this session" the whole session

#### Scenario: Short agents
- **WHEN** the agents are short lookups or one-shot reviews
- **THEN** the section says that they do not count towards the limit

#### Scenario: Waiting for a background agent
- **WHEN** an agent runs in the background
- **THEN** the section says not to poll it

#### Scenario: Another number is set
- **WHEN** the user, or a limit the project states, gives another number
- **THEN** the section says that this number replaces the default of 3

#### Scenario: A skill requires a subagent
- **WHEN** a skill or instruction requires a subagent for work that looks small enough to do inline
- **THEN** the section says that the requirement still applies
