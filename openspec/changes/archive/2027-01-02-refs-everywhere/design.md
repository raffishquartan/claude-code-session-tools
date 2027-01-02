## Context

`lib/projects.py` reads an argument once, in the command. Below it, 6.26.0 passes the bare name on as a `str`.

## Goals / Non-Goals

**Goals:** no function guesses a kind; a wrong call is a type error; new data says the kind; what machines share does not change.

**Non-Goals:** moving data that exists, the gate while that is pending, rollback (second part); task lists (third); records for repos (7.1), `ccp` for repos
(7.2), runs in repos (7.3).

## Decisions

- **`Ref` is in `lib/refs.py`, without imports from the package.** Stores and messages need it, and `lib/projects.py` imports both. One module would be a cycle.
- **The refusal comes before everything else**, also before the automatic sync of hooks and the notice of an update: nothing may be changed by a command that
  is then refused. The refusal prints the command as it was given, with one word replaced.
- **Both roots have the name: two lines.** Choosing one would be the guess that this change removes. A command that takes no repos yet prints both and says so.
- **`Ref.id_seed` is the bare name for a project for ever.** Another seed would make an adopted project look as if it were not, add each link and index entry a
  second time, and differ from a machine with an older release. `repo:<name>` cannot collide with it, since a name holds no `:`.
- **Folders, not file names, say the kind** (`projects/alpha.db`), because `:` cannot be in a file name on every system. Partitions of messages do this already.
- **A bare recipient counts only in the partition of its folder.** There the partition says the kind. In `_global` nothing does, and delivering it to both
  would give a message to the wrong one.
- **Messages are addressed by a label, not by a `Ref`.** A folder such as `.dotfiles`, or one outside the roots, has sessions and messages but no valid `Ref`.
  `Label` is its own type, so that a name cannot be passed for it. A path reaches such a folder; a name cannot.
- **`ccp` takes no first part of a name.** What a part means changes with each new folder, which is the fault this change removes.
- **JSON `project` changes its value** rather than staying bare beside `ref`: a program that compares it with a name must be changed once, and a program that
  passes it on to a command goes on working.

## Risks / Trade-offs

- [Stores are not found until the second part is there] → The parts are released together; the proposal and the changelog say so.
- [A caller outside the type check passes a `str`] → `Ref` has attributes that a `str` has not (`relpath`, `id_seed`), so the first use fails.
- [A program reads the old `project` of JSON output] → The changelog starts with it; `name` holds the bare name.
- [Two machines with different releases] → Dumps, ids and partitions are the same in both.
