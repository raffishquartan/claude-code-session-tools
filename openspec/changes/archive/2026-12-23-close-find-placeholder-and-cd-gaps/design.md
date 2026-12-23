## Decisions

- **Refuse on `{}` in the target**, not by carrying the `find` start paths into the code text: one check
  covers any depth of shell and any interpreter, and fails closed. A real file name holding `{}` is
  refused, which is rare enough to accept.
- **Only a leading `cd DIR &&`.** `&&` means the rest runs only if the change worked, so DIR is known. A `;`,
  a variable, a substitution, `cd -` or a later `cd` is not followed. Following it affects only which script
  file is read, never which delete target is allowed.
