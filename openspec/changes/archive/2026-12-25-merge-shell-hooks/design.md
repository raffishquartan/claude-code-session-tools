# Design

## Decisions

1. The hook keeps the name `bash-hard-deny`; the review keeps its module and its telemetry name, so
   recorded history still reads the same.
2. With blocking on, `dangerous`, an answer with no verdict and a review that breaks need a code.
   `suspicious` and a model that is unavailable or times out allow: the rules have already passed,
   and an outage must not stop every shell command.
3. The code is checked after the verdict, through the 8-digit gate, so it covers one exact command
   once. A later review that says `safe` allows the command without it.
4. With blocking on the cache matches exact commands only, more commands reach the model, the hook
   entry gets `onFailure: block` and the refusal is printed before anything is stored.
5. Not reviewed: what the trivial verbs run (`python3 x.py`, `npm publish`), and script files run by
   other means than the allowlist knows. The 8-digit gate's shell actions cover the named ones.
