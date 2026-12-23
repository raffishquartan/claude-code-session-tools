## Decisions

- **Refuse on `{}` in the target**, not by carrying the `find` start paths into the code text: one check
  covers any depth of shell, and the same rule is applied to move sources and inline-script paths. A real
  file name holding `{}` is refused, as is `{}` inside shell code even when `find` searches `/tmp`. A move of `{}` is
  refused even when `find` searches the scratchpad, where the matching delete is allowed.
- **Only a leading `cd DIR &&`.** `&&` means the rest runs only if the change worked, so DIR is known. A `;`,
  a variable, a substitution, `cd -` or a later `cd` is not followed. Following it affects only which script
  file is read, never which delete target is allowed.
