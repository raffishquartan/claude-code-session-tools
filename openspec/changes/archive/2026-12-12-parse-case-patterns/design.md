## Decisions

- Recognise a case statement only when the current command has no redirection and, after any
  leading shell keywords, is exactly the three words `case WORD in`, with `case` and `in` unquoted
  in the source text. Otherwise bash runs what follows as commands.
- `esac` counts only unquoted.
- A pattern alternative is exactly one word followed by `|` or `)`, so pattern position can never
  swallow a command with arguments.
- A case body ends at `;;`, `;&`, `;;&` or `esac` in command position.

## Non-goals

These keep over-blocking only: `case WORD` with `in` on a later line, extglob patterns such as
`@(a|b)`, and the zsh terminator `;|`.
