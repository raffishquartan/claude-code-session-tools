---
name: generate-8digit-code
description: Generate a cryptographically random 8-digit confirmation code. ALWAYS use this skill when you need an 8-digit code for a gated action — never invent or guess a number yourself. Triggers on any situation requiring an 8-digit confirmation: an action that cannot be undone and that no check can settle (deleting sessions, paying, sending to other people), an instruction that asks for a code, or the confirm-8digit hook asking for one. Pushing a branch and merging a reviewed pull request need no code unless the hook asks.
---

# Generate 8-digit confirmation code

**Always use this skill when you need an 8-digit confirmation code. Never invent a number yourself.**

LLMs are not random number generators. A model-generated "random" number is predictable and statistically biased. The `confirm-8digit` hook exists precisely to ensure gated actions require genuine confirmation — that guarantee is undermined if the code is pseudo-random or pattern-based.

## When to use

- Not for a call the `confirm-8digit` hook gates: its refusal, and `ccst gate offer`, already hold a fresh code (see below).
- The `delete-sessions` skill's `--execute` confirmation gate (the script already calls `secrets.randbelow` internally — this skill is for cases where you are constructing the gate yourself in plain text, e.g. "Respond with NNNNNNNN").
- Any other situation where you intend to offer the user an 8-digit code and ask them to type it back before proceeding.

## When NOT to use

- Pushing a branch or merging a reviewed pull request, unless the hook asks for a code. Check that it is right, do it, and report what was checked.
- The `delete-sessions` script — it generates its own code via `secrets.randbelow` internally; you do not need to supply one.
- Verification of a code the user already typed — that is handled by `hooks.confirm_8digit` (the hook reads the transcript automatically).

## How to generate the code

Run the bundled script and capture its output:

```bash
python3 ~/.claude/skills/generate-8digit-code/scripts/generate_8digit_code.py
```

The script prints exactly one 8-digit zero-padded decimal string followed by a newline. Use that string verbatim as the code.

## Ask before the first attempt

When you know a call needs a code, do not try it first. Print the offer:

```bash
ccst gate offer --command 'git push origin v1.2.0'
```

Give the command exactly as you will run it, from the folder you will run it in (or `--folder DIR`). For another tool, save
`{"tool_name": "...", "tool_input": {...}}` to a file and use `--call-file FILE`. It runs nothing, and says so when no code is needed.
Send what it prints between the `---` rules, unchanged. If you tried the call and it was refused, the refusal holds the same text.

If it tells you to run `ccst gate wait CODE --context '...'`, do that in the background after sending the message. Put in the context why the
call is needed, in one short sentence with nothing secret: it goes to the user's phone, marked as what the session says, after a summary
the gate writes itself. At most 10 calls can be asked for this way. Make the call when it reports the approval.

## How to present the code to the user

The `confirm-8digit` gate approves named actions only. Each has an approval line beginning `APPROVE`. Send one
message that says in plain words what will happen, holds every approval line unchanged on its own line in a code block, and then:

> Respond with `NNNNNNNN` to confirm.

For example:

```
APPROVE mcp__example__send_message | recipient=alice | message=hello [#0123456789abcdef01234567]
```

- Put all the lines and the code in the same text block, with no other code anywhere in the message.
- One code runs each listed call once. A changed input has a different line and needs a new approval.
- Do not write the code again in a later message: a code that appears twice approves nothing.
- Do not proceed until the user has replied with exactly the eight digits and nothing else, or `ccst gate wait` has reported the approval.
- For a confirmation the gate does not check, state the exact action beside the code in the same way.

## Why the script path works

`~/.claude/skills/generate-8digit-code/` is a symlink (created by `ccst skills install`) into the installed `claude-code-session-tools` source tree, so the script path resolves correctly regardless of where the package was installed.
