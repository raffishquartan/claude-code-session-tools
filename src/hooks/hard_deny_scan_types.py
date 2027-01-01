"""The tables of program names and the records that bash-hard-deny's command scan uses."""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from hooks.hard_deny_code import NameInfo
from hooks.shell_names import ASSIGNMENT_RE, PREFIX_KEYWORDS
from hooks.shell_parse import Heredoc, SimpleCommand, Word

if TYPE_CHECKING:
    from hooks.bash_hard_deny import HookContext


# ---- Command-position scan (parsed simple commands) ----
#
# The command is split into simple commands by hooks.shell_parse, so a delete verb
# counts only where the shell would run it. Wrappers (env, command, nohup, ...),
# shells given -c, eval, find and xargs are unwrapped to the command they run.

_DELETE_VERBS = frozenset(
    {"rm", "rmdir", "unlink", "shred", "grm", "grmdir", "gunlink", "gshred"}
)
# Verbs that never follow a final symlink, so a target that does not exist yet is
# safe: whatever the same command later creates there, only that name is removed.
_NO_FOLLOW_VERBS = frozenset({"rm", "rmdir", "unlink", "grm", "grmdir", "gunlink"})
# Commands that can create or swap a path for a symlink before a later delete in
# the same command runs; their presence disables the scratchpad allowance.
_LINK_OR_MOVE_COMMANDS = frozenset({
    "ln", "gln", "link", "glink", "mv", "gmv", "cp", "gcp", "rsync", "tar", "gtar",
    "unzip", "ditto", "install", "ginstall", "cpio", "git",
})
_SHELLS = frozenset({"sh", "bash", "zsh", "dash", "ksh", "mksh", "ash", "fish", "csh", "tcsh"})
# Commands that run code the hook cannot see: a string they execute later or
# elsewhere (trap, ssh, su -c, watch, ...), a file (source, make), or a language
# with its own process/file API (awk system(), perl, ruby). Their presence makes the
# command opaque: see _Scan.opaque.
_OPAQUE_RUNNERS = frozenset({
    "source", ".", "trap", "ssh", "su", "watch", "script", "flock", "parallel",
    "awk", "gawk", "mawk", "nawk", "perl", "ruby", "php", "lua", "tclsh", "expect",
    "make", "gmake", "at", "batch", "tmux", "screen", "osascript", "sudo", "doas",
    "let", "[[", "declare", "typeset",
})
_CWD_CHANGERS = frozenset({"cd", "pushd", "popd"})
_KEYWORDS = PREFIX_KEYWORDS
_HEADER_KEYWORDS = frozenset({"for", "case", "select", "in", "esac", "done", "fi"})
_INTERP_WORD_RE = re.compile(
    r"^(i?python[0-9.]*|micropython|pypy[0-9.]*|node|nodejs|bun|deno)$"
)
_ASSIGNMENT_RE = ASSIGNMENT_RE

# Wrappers (and how their arguments lead to the command) live in hooks.shell_names.WRAPPERS and
# WRAPPER_PAIRS.
_ENV_ARG_OPTS = frozenset({"-u", "--unset", "-P"})
_XARGS_ARG_OPTS = frozenset({
    "-a", "-d", "-E", "-I", "-L", "-n", "-P", "-s", "--arg-file", "--delimiter",
    "--max-lines", "--max-args", "--max-procs", "--max-chars", "--process-slot-var",
})
_FIND_ACTIONS_EXEC = frozenset({"-exec", "-execdir", "-ok", "-okdir"})
# xargs and find -exec run a further command; bound how deeply that may nest.
_MAX_NESTING = 20

# ---- Code the line builds or feeds (spec hooks/bash-hard-deny-unreadable-code) ----

# Commands that run a privileged command (rule 10).
_PRIVILEGE_COMMANDS = frozenset({
    "sudo", "sudoedit", "doas", "su", "pkexec", "run0", "please", "gosu", "su-exec", "ksu",
    "pfexec", "runuser", "setpriv", "machinectl", "systemd-run",
})
_PRIVILEGE_MENTION_RE = re.compile(r"(?<![\w.-])(sudo|doas)(?![\w-])")
# AppleScript `with administrator privileges`, JXA `{administratorPrivileges: true}`.
_ADMIN_PRIVILEGES_RE = re.compile(
    r"with\s+administrator\s+privileges|administratorPrivileges", re.IGNORECASE
)
# Programs that delete their operands, and the delete verb whose rules they follow.
_DELETE_PROGRAMS = {"srm": "shred", "wipe": "shred", "rimraf": "rm", "trash": "rm", "trash-put": "rm",
                    "rmtrash": "rm", "safe-rm": "rm", "trash-rm": "rm"}
_DELETE_PROGRAM_RE = re.compile(r"\b(?:" + "|".join(sorted(_DELETE_PROGRAMS)) + r")\b", re.IGNORECASE)
# Variables whose value a program runs as a shell command.
_COMMAND_VARIABLES = frozenset({
    "GIT_PAGER", "PAGER", "MANPAGER", "GIT_EDITOR", "EDITOR", "VISUAL", "GIT_SEQUENCE_EDITOR",
    "GIT_SSH_COMMAND", "GIT_SSH", "GIT_EXTERNAL_DIFF", "GIT_ASKPASS", "SSH_ASKPASS",
    "SUDO_ASKPASS", "GIT_PROXY_COMMAND", "LESSOPEN", "LESSCLOSE", "BROWSER", "FCEDIT", "RSYNC_RSH",
    "PROMPT_COMMAND", "PS0", "PS1", "PS2", "PS4", "PROMPT", "RPROMPT",
})
# Variables naming files a program loads (D6): file lists and directory lists.
_LOADER_FILE_VARIABLES = frozenset({
    "LD_PRELOAD", "DYLD_INSERT_LIBRARIES", "PYTHONSTARTUP", "BASH_ENV", "ENV", "GIT_CONFIG_GLOBAL",
    "GIT_CONFIG_SYSTEM", "GIT_CONFIG",
})
_LOADER_DIR_VARIABLES = frozenset({
    "LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH", "PERL5LIB", "RUBYLIB", "PYTHONPATH", "NODE_PATH",
})
# Commands that only read the files they name (D6), so naming a file is not writing it.
_NON_WRITERS = frozenset({
    "cat", "ls", "head", "tail", "wc", "stat", "file", "grep", "egrep", "fgrep", "rg", "ag", "test",
    "[", "[[", "echo", "printf", "chmod", "chown", "touch", "mkdir", "realpath", "readlink",
    "dirname", "basename", "which", "type", "diff", "cmp", "less", "more", "bat", "shellcheck",
    "md5", "md5sum", "shasum", "sha256sum", "sha1sum", "find", "fd", "tree", "du", "pwd", "true",
    "false", "mypy", "pyright", "flake8", "pylint", "pyflakes", "bandit", "yamllint", "jq", "yq",
    "sort", "uniq", "cut", "tr", "nl", "od", "xxd", "hexdump", "strings", "lsof", "open", "code",
    "cd", "pushd", "popd", "export", "set", "unset", "local", "declare", "typeset", "readonly",
    "sleep", "kill", "pkill", "pgrep", "ps", "date", "wait", "exit", "return", "shift", "read",
})
# Commands that only test or mark a file by name: they neither write it nor print its name.
_NAME_ONLY_READERS = frozenset({"chmod", "test", "["})
_GIT_READ_SUBCOMMANDS = frozenset({
    "add", "diff", "log", "status", "blame", "ls-files", "show", "grep", "rev-parse", "branch",
    "commit", "stash", "fetch", "push", "pull", "remote", "tag",
})
# Commands that transform a file already on disk with a literal program (D6): opacity only.
_SOFT_WRITERS = frozenset({
    "gcc", "cc", "clang", "g++", "c++", "clang++", "go", "rustc", "cargo", "javac", "tsc", "swiftc",
    "zig", "ruff", "black", "isort", "prettier", "eslint", "gofmt", "rustfmt", "clang-format",
    "patch",
})
# Commands that write files named in their arguments by copying or fetching (D6).
_COPY_WRITERS = frozenset({
    "cp", "gcp", "mv", "gmv", "ln", "gln", "install", "ginstall", "sponge", "tee", "dd", "rsync",
    "ditto", "curl", "wget", "scp",
})
# Archive extractors write names the hook cannot see.
_EXTRACTORS = frozenset({"unzip", "7z", "7za", "cpio", "bsdtar", "tar", "gtar"})
# Language and tool families (D6): a file matching a pattern is loaded by any command of the family.
_FAMILIES: tuple[tuple[frozenset[str], tuple[str, ...]], ...] = (
    (frozenset({"python", "pypy", "pytest", "pip", "pip3", "uv", "uvx", "poetry", "pdm", "hatch",
                "tox", "nox", "ipython"}),
     ("*.py", "*.pth", "*.pyc", "setup.cfg", "pyproject.toml", "tox.ini")),
    (frozenset({"node", "nodejs", "npm", "npx", "yarn", "pnpm", "bun", "bunx", "deno", "tsx",
                "ts-node"}),
     ("*.js", "*.mjs", "*.cjs", "*.ts", "*.tsx", "*.jsx", "package.json", ".npmrc")),
    (frozenset({"ruby", "bundle", "rake", "irb", "gem"}), ("*.rb", "gemfile", "rakefile")),
    (frozenset({"perl"}), ("*.pl", "*.pm")),
    (frozenset({"make", "gmake"}), ("makefile", "gnumakefile", "*.mk")),
    (frozenset({"cargo"}), ("build.rs", "cargo.toml")),
    (frozenset({"just"}), ("justfile", ".justfile")),
    (frozenset({"pre-commit"}), (".pre-commit-config.yaml",)),
    (frozenset({"direnv"}), (".envrc",)),
)
_SHELL_FAMILY = ("*.sh", "*.bash", "*.zsh", ".zshenv", ".zshrc", ".zprofile", ".zlogin",
                 ".bashrc", ".bash_profile", ".profile", ".envrc")
_SYSTEM_DIRS = ("/usr/", "/bin/", "/sbin/", "/opt/homebrew/", "/System/", "/Library/")
_PYTHON_NAME_RE = re.compile(r"^(i?python[0-9.]*|pypy[0-9.]*|micropython)$")
# Programs that read file names (not code) from stdin, so `xargs -I` fed by them supplies names.
_FILE_LISTERS = frozenset({"find", "gfind", "fd", "ls", "sort", "uniq", "head", "tail", "rg"})
_GIT_LISTING = frozenset({"ls-files", "diff", "status", "ls-tree", "rev-list", "for-each-ref"})
# Runners whose arguments are shell text (D4, D13): option that holds the text, if any.
_SHELL_TEXT_RUNNERS = frozenset({"watch", "ssh", "trap", "su", "script", "flock", "emulate"})
# Commands whose code text decides whether they write a script it runs (_runs_in_code_text). Not
# git: `git config core.hooksPath x` stores the path it names.
_CODE_TEXT_RUNNERS = _SHELLS | {"eval", "ssh", "watch", "trap", "su", "flock"}
# Tests `[` makes without evaluating a value as arithmetic (_is_test_bracket).
_PLAIN_UNARY_TESTS = frozenset(f"-{c}" for c in "nzefdrwxsLhpSbcgukOGN")
_STRING_TESTS = frozenset({"=", "==", "!=", "<", ">", "-nt", "-ot", "-ef"})
_ARITHMETIC_TESTS = frozenset({"-eq", "-ne", "-lt", "-le", "-gt", "-ge"})
# Commands that make a line one whose written names may not be spelled out: copies, fetches and
# extractions, and the runners that take names or commands from elsewhere.
_UNSPELLED_WRITERS = _COPY_WRITERS | _EXTRACTORS | {"xargs", "gxargs", "parallel"}
# Commands that hand a name they are given to another command or variable (_loose_names).
_NAME_CARRIERS = frozenset({
    "export", "set", "local", "declare", "typeset", "readonly", "read", "printf", "find", "gfind",
    "fd",
})
# The operators of `${X}` and of `${X:-word}` or `${X:+word}` with a literal word.
_PLAIN_OPS_RE = re.compile(r"(?::?[-+][\w./ -]*)?")
_LOOSE_SPLIT_RE = re.compile(r"[\s'\"=:,;()<>|&{}]+")
_SSH_VALUE_OPTS = frozenset("bcDEeFIiJLlmOopQRSWw")


@dataclass(frozen=True, slots=True)
class _Delete:
    """One delete: each target must pass the scratchpad check. ``allow_missing``
    says whether a not-yet-existing target is safe for this verb. ``overwrites`` marks
    ``shred``, which destroys file content shared with every hard link. ``root_ok``
    marks ``find -mindepth 1``, whose start path may be the scratchpad itself."""

    targets: tuple[Word, ...]
    allow_missing: bool
    overwrites: bool = False
    root_ok: bool = False


@dataclass(frozen=True, slots=True)
class _Feed:
    """Where a simple command's stdin comes from, as far as running a program from it matters.

    ``pipe``: an earlier command in the line ends with a pipe (``{ }``, ``if`` and loops pass it
    on). ``pipe_text``: the exact text of a readable producer piped directly into the command.
    ``producers``: the commands earlier in the same pipeline. ``dup``: stdin duplicated from a
    descriptor. ``procsub``: inside a process substitution, under ``coproc``, or stdin redirected
    from a process substitution. ``stdin_file``: a literal ``<`` target. ``xargs_replace``: run by
    ``xargs`` with a replacement string; ``xargs_names``: that xargs is fed by file listers only."""

    pipe: bool = False
    pipe_text: str | None = None
    producers: tuple[SimpleCommand, ...] = ()
    dup: bool = False
    procsub: bool = False
    stdin_file: Word | None = None
    heredocs: tuple[Heredoc, ...] = ()
    xargs_replace: bool = False
    xargs_names: bool = False


@dataclass(frozen=True, slots=True)
class _Write:
    """A file the line writes: ``path`` (literal, or empty when ``everything``), the writing
    command's serial id, and the exact text written when the producer is readable."""

    path: str
    cid: int
    content: str | None
    append: bool = False
    everything: bool = False
    soft: bool = False


@dataclass(frozen=True, slots=True)
class _Exec:
    """A path the line executes, sources, includes or loads. ``kind`` is ``exact`` (a script
    operand or program path), ``name`` (a command name, so only redirect-style writes count),
    ``pattern`` (fnmatch, ``*`` for an operand the hook cannot spell out), or ``dir``.
    ``executor`` is ``shell``, ``python`` or ``other``."""

    path: str
    cid: int
    kind: str
    executor: str
    # The executing command's stdin, which a script it runs inherits.
    feed: _Feed | None = None
    # A script file named to an interpreter (not sourced, nor run by its path).
    interpreted: bool = False


@dataclass(frozen=True, slots=True)
class _CommandText:
    """The text of one simple command, for finding commands that name a written path."""

    cid: int
    name: str
    text: str
    role: str  # "reader", "soft", "copy", "code" (inline interpreter code) or "other"
    # Python code the command runs from the line (inline or heredoc): its writes can be read.
    py_code: str | None = None


@dataclass(frozen=True, slots=True)
class _NestedCommand:
    """One command of a code text: its serial id and how often each token occurs in the words the
    hook can spell out. ``name_only`` marks a _NAME_ONLY_READERS command whose output no other
    command reads."""

    cid: int
    tokens: Counter[str]
    name_only: bool


@dataclass(slots=True)
class _CodeText:
    """A text a command was given to run, parsed in full, and the commands in it by token."""

    text: str
    by_token: dict[str, list[_NestedCommand]] = field(default_factory=dict)


@dataclass(slots=True)
class _Scan:
    """What a command does that matters to the delete checks.

    ``opaque`` means the command runs code the hook cannot read (a dynamic command
    word or ``-c``/``eval`` argument, a shell reading stdin, ``source``, ``trap``,
    ``ssh``, a function definition, a heredoc next to a code runner, ...). An opaque
    command gets no scratchpad allowance and is blocked whenever its text mentions a
    delete, which is what the hook did before it parsed commands."""

    deletes: list[_Delete] = field(default_factory=list)
    # Why some delete's targets cannot be known, as trigger identifiers (_UNRESOLVABLE_*).
    unresolvable: list[str] = field(default_factory=list)
    command_names: set[str] = field(default_factory=set)
    cwd_changed: bool = False
    # The directory words of every `cd` and `pushd`.
    cwd_words: list[Word] = field(default_factory=list)
    inline_scripts: list[str] = field(default_factory=list)
    mv_commands: list[tuple[Word, ...]] = field(default_factory=list)
    # The arguments of each git command, and whether xargs adds more of them from stdin.
    git_commands: list[tuple[tuple[Word, ...], bool]] = field(default_factory=list)
    # Each kind of construct that made the command opaque, as trigger identifiers
    # (_OPAQUE_* or opaque-runner:<name>), in the order found.
    opacity: list[str] = field(default_factory=list)
    runs_code: bool = False
    data_heredoc: bool = False
    decoded_words: list[str] = field(default_factory=list)
    # Every command of the line is a read-only companion or whitelisted runner
    # (hard_deny_shapes.line_is_read_only): only then is a read-only awk not opaque.
    read_only_line: bool = False
    # Code the line builds or feeds that the hook cannot read: _UNREADABLE_* trigger identifiers.
    unreadable: list[str] = field(default_factory=list)
    # Privilege commands found in command positions: privilege:<name> trigger identifiers.
    privilege: list[str] = field(default_factory=list)
    # Variables the line sets (hard_deny_code.analyse_names), extended by every nested text.
    names: NameInfo = field(default_factory=NameInfo)
    # Python code from the line (inline -c, here-strings): shell-outs to a delete are refused.
    python_code: list[str] = field(default_factory=list)
    # Python text the line writes and runs, or pipes into python: any delete call is refused.
    python_files: list[str] = field(default_factory=list)
    # Inline node, bun and deno code: deletes and child_process calls to a delete are refused.
    node_code: list[str] = field(default_factory=list)
    # Inline R or Julia code calls a delete.
    language_delete: bool = False
    # Write then execute (D6).
    writes: list[_Write] = field(default_factory=list)
    executions: list[_Exec] = field(default_factory=list)
    # The same executions by command, for _executes_token (filled by _evaluate_writes).
    executions_by_cid: dict[int, list[_Exec]] = field(default_factory=dict)
    # The recorded texts by command, for _runs_in_code_text (filled by _evaluate_writes).
    texts_by_cid: dict[int, list[_CommandText]] = field(default_factory=dict)
    # samefile results by path pair (cached; a slow file system must not multiply them).
    same_files: dict[tuple[str, str], bool] = field(default_factory=dict)
    texts: list[_CommandText] = field(default_factory=list)
    family_cids: dict[int, set[int]] = field(default_factory=dict)
    serial: int = 0
    # The code texts each command was given, by the command's serial id; the command whose
    # arguments are being scanned (0: none); and the code text whose commands are being scanned.
    code_texts: dict[int, list[_CodeText]] = field(default_factory=dict)
    runner_cid: int = 0
    code_text: _CodeText | None = None
    # Names, in the line or a code text, that a writer could pick up unseen (_loose_names).
    loose_names: set[str] = field(default_factory=set)
    ctx:HookContext | None = None
    # Every program in a command position with its arguments, and whether xargs adds more, and
    # every word a redirection writes to. Read by hooks.shell_actions; no delete check uses them.
    argvs: list[tuple[str, tuple[Word, ...], bool]] = field(default_factory=list)
    redirect_targets: list[Word] = field(default_factory=list)
    # Those a redirection replaces the content of, rather than appends to.
    truncated_targets: list[Word] = field(default_factory=list)
    # Commands behind a wrapper or `fd -x` that is read only to add refusals (_only_adding): those
    # commands' serial ids, whether one is being read, and whether one changed the directory.
    added_cids: set[int] = field(default_factory=set)
    adding: bool = False
    added_cwd_change: bool = False
    # Command lines other programs run from their arguments or input (hard_deny_arguments).
    hidden_commands: list[str] = field(default_factory=list)
    # Functions the line defines, commands fed directly by a pipe, and whether a program reader is
    # left with no program of its own (_function_runs_pipe).
    functions: set[str] = field(default_factory=set)
    piped_names: set[str] = field(default_factory=set)
    reads_inherited_stdin: bool = False
    # A heredoc was written to anything but a `.md` or `.txt` file.
    data_heredoc_to_code: bool = False
    # Names of the Markdown files the line writes from a heredoc.
    documents: set[str] = field(default_factory=set)
    # The whole command line, for hooks.known_values.
    command: str = ""
    # A command that could show its content names the telemetry database.
    telemetry_db_named: bool = False
    # The rules that refuse the gh, curl, wget, http and xh commands found (hard_deny_remote).
    remote_calls: set[str] = field(default_factory=set)
    # Analysis work done and its deadline (_spend): a slow analysis refuses, never times out.
    work: int = 0
    deadline: float = 0.0

    @property
    def opaque(self) -> bool:
        return bool(self.opacity)

    @property
    def unresolvable_delete(self) -> bool:
        return bool(self.unresolvable)


_DELETE_VERB_MENTION_RE = re.compile(
    r"\b(" + "|".join(sorted(_DELETE_VERBS, key=len, reverse=True)) + r")\b", re.IGNORECASE
)
# What an opaque or unparseable command must not mention: a delete verb, a find
# delete action, xargs, or an inline-script delete call.
_OPAQUE_DELETE_MENTION_RE = re.compile(
    _DELETE_VERB_MENTION_RE.pattern
    + r"|-delete\b|-exec(dir)?\b|-ok(dir)?\b|\bxargs\b"
    + r"|os\.remove|os\.unlink|os\.rmdir|shutil\.rmtree|unlinkSync|rmdirSync|rmSync"
    + r"|\.unlink\(|\.rmdir\(|\bunlink\(|\bsystem\(|\bDeno\.remove",
    re.IGNORECASE,
)
# The same, for a line that is opaque only because it writes a heredoc and runs code. There a verb that begins a
# file's name (`rm-old.md`), `-delete` inside one, and `xargs` with a program that only prints are no mentions.
_XARGS_PRINTS = r"(?:\s+-(?:0|r|t|[nPL]\s*\d+))*\s+(?:basename|dirname|wc|stat|file|readlink|realpath)(?=[\s|;&)]|$)"
_HEREDOC_DELETE_MENTION_RE = re.compile(
    _OPAQUE_DELETE_MENTION_RE.pattern
    .replace(
        _DELETE_VERB_MENTION_RE.pattern,
        _DELETE_VERB_MENTION_RE.pattern + r"(?!(?:-[\w-]+)?\.(?:md|txt|sh|bash|zsh|bats|py|json|ya?ml|toml|html)\b)",
    )
    .replace(r"|-delete\b", r"|(?<![\w./])-{1,2}delete\b(?!-)")
    .replace(r"\bxargs\b", r"\bxargs\b(?!" + _XARGS_PRINTS + ")"),
    re.IGNORECASE,
)
