"""Names that bash and zsh treat specially, for bash-hard-deny's fixed-variable shape.

Hand-written from the shells' manuals, not generated:
- builtins and reserved words: bash 5.2 manual ("Shell Builtin Commands", "Reserved Words") and
  zsh 5.9 ``zshbuiltins``, ``zshmodules`` (every module distributed with zsh) and ``zshmisc``
  (reserved words and precommand modifiers);
- managed variables: bash 5.2 manual ("Shell Variables") and zsh 5.9 ``zshparam`` ("Parameters
  Set By The Shell", "Parameters Used By The Shell") plus the special parameters of the zsh
  modules.

``tests/test_bash_hard_deny_shell_names.py`` asks each installed shell for its own lists and fails
if a name is missing here.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

# Keywords that may stand in front of a command in a simple command, as the parser splits it.
PREFIX_KEYWORDS: frozenset[str] = frozenset(
    {"!", "{", "}", "if", "then", "else", "elif", "while", "until", "do"}
)
# An assignment word: name, optional subscript, optional `+`, then `=`.
ASSIGNMENT_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)(\[[^\]]*\])?(\+?)=")

SHELL_BUILTINS: frozenset[str] = frozenset({
    # bash builtins and reserved words
    ":", ".", "[", "[[", "]]", "!", "{", "}", "alias", "bg", "bind", "break", "builtin", "caller",
    "case", "cd", "command", "compgen", "complete", "compopt", "continue", "coproc", "declare",
    "dirs", "disown", "do", "done", "echo", "elif", "else", "enable", "esac", "eval", "exec", "exit",
    "export", "false", "fc", "fg", "fi", "for", "function", "getopts", "hash", "help", "history",
    "if", "in", "jobs", "kill", "let", "local", "logout", "mapfile", "popd", "printf", "pushd",
    "pwd", "read", "readarray", "readonly", "return", "select", "set", "shift", "shopt", "source",
    "suspend", "test", "then", "time", "times", "trap", "true", "type", "typeset", "ulimit",
    "umask", "unalias", "unset", "until", "wait", "while",
    # zsh builtins, reserved words and precommand modifiers
    "-", "autoload", "bindkey", "bye", "chdir", "disable", "emulate", "end", "float", "foreach",
    "functions", "getln", "integer", "limit", "log", "nocorrect", "noglob", "print", "private",
    "pushln", "r", "rehash", "repeat", "sched", "setopt", "ttyctl", "unfunction", "unhash",
    "unlimit", "unsetopt", "vared", "whence", "where", "which", "zcompile", "zle", "zmodload",
    "zparseopts", "zregexparse", "zstyle", "compadd", "comparguments", "compcall", "compctl",
    "compdescribe", "compfiles", "compgroups", "compquote", "compset", "comptags", "comptry",
    "compvalues",
    # zsh module builtins
    "cap", "getcap", "setcap", "clone", "strftime", "chgrp", "chmod", "chown", "ln", "mkdir", "mv",
    "rm", "rmdir", "sync", "zf_chgrp", "zf_chmod", "zf_chown", "zf_ln", "zf_mkdir", "zf_mv",
    "zf_rm", "zf_rmdir", "zf_sync", "ztie", "zuntie", "zgdbmpath", "nameref", "example",
    "pcre_compile", "pcre_match", "pcre_study", "zprof", "zpty", "zselect", "zsocket", "stat",
    "zstat", "syserror", "sysopen", "sysread", "sysseek", "syswrite", "zsystem", "ztcp",
    "echotc", "echoti", "zcurses", "zformat", "zftp", "zgetattr", "zsetattr", "zdelattr",
    "zlistattr",
})

SHELL_MANAGED_NAMES: frozenset[str] = frozenset({
    # bash (and zsh: "_" is the last argument of the previous command)
    "_", "BASH", "BASHOPTS", "BASHPID", "BASH_ALIASES", "BASH_ARGC", "BASH_ARGV", "BASH_ARGV0",
    "BASH_CMDS", "BASH_COMMAND", "BASH_COMPAT", "BASH_ENV", "BASH_EXECUTION_STRING",
    "BASH_LINENO", "BASH_LOADABLES_PATH", "BASH_MONOSECONDS", "BASH_REMATCH", "BASH_SOURCE",
    "BASH_SUBSHELL", "BASH_TRAPSIG", "BASH_VERSINFO", "BASH_VERSION", "BASH_XTRACEFD", "CDPATH",
    "CHILD_MAX", "COLUMNS", "COMP_CWORD", "COMP_KEY", "COMP_LINE", "COMP_POINT", "COMP_TYPE",
    "COMP_WORDBREAKS", "COMP_WORDS", "COMPREPLY", "COPROC", "DIRSTACK", "EMACS", "ENV",
    "EPOCHREALTIME", "EPOCHSECONDS", "EUID", "EXECIGNORE", "FCEDIT", "FIGNORE", "FUNCNAME",
    "FUNCNEST", "GLOBIGNORE", "GLOBSORT", "GROUPS", "HISTCMD", "HISTCONTROL", "HISTFILE",
    "HISTFILESIZE", "HISTIGNORE", "HISTSIZE", "HISTTIMEFORMAT", "HOME", "HOSTFILE", "HOSTNAME",
    "HOSTTYPE", "IFS", "IGNOREEOF", "INPUTRC", "INSIDE_EMACS", "LANG", "LC_ALL", "LC_COLLATE",
    "LC_CTYPE", "LC_MESSAGES", "LC_NUMERIC", "LC_TIME", "LINENO", "LINES", "MACHTYPE", "MAIL",
    "MAILCHECK", "MAILPATH", "MAPFILE", "OLDPWD", "OPTARG", "OPTERR", "OPTIND", "OSTYPE", "PATH",
    "PIPESTATUS", "POSIXLY_CORRECT", "PPID", "PROMPT_COMMAND", "PROMPT_DIRTRIM", "PS0", "PS1",
    "PS2", "PS3", "PS4", "PWD", "RANDOM", "READLINE_ARGUMENT", "READLINE_LINE", "READLINE_MARK",
    "READLINE_POINT", "REPLY", "SECONDS", "SHELL", "SHELLOPTS", "SHLVL", "SRANDOM", "TERM",
    "TEXTDOMAIN", "TEXTDOMAINDIR", "TIMEFORMAT", "TMOUT", "TMPDIR", "UID", "auto_resume",
    "histchars",
    # zsh
    "ARGC", "argv", "CPUTYPE", "EGID", "ERRNO", "GID", "HISTCHARS", "HOST", "LOGNAME", "MATCH",
    "MBEGIN", "MEND", "match", "mbegin", "mend", "reply", "status", "pipestatus", "TRY_BLOCK_ERROR",
    "TRY_BLOCK_INTERRUPT", "TTY", "TTYIDLE", "USERNAME", "VENDOR", "ZSH_ARGZERO",
    "ZSH_EXECUTION_STRING", "ZSH_EVAL_CONTEXT", "zsh_eval_context", "ZSH_NAME", "ZSH_PATCHLEVEL",
    "ZSH_SUBSHELL", "ZSH_VERSION", "cdpath", "fignore", "fpath", "FPATH", "histchars", "KEYTIMEOUT",
    "KEYBOARD_HACK", "LISTMAX", "LOGCHECK", "mailpath", "manpath", "MANPATH", "module_path",
    "MODULE_PATH", "NULLCMD", "path", "POSTEDIT", "prompt", "PROMPT", "PROMPT2", "PROMPT3",
    "PROMPT4", "psvar", "PSVAR", "READNULLCMD", "REPORTMEMORY", "REPORTTIME", "RPROMPT", "RPS1",
    "RPROMPT2", "RPS2", "SAVEHIST", "SPROMPT", "STTY", "TERMINFO", "TERMINFO_DIRS", "TIMEFMT",
    "TMPPREFIX", "WATCH", "watch", "WATCHFMT", "WORDCHARS", "ZBEEP", "ZDOTDIR", "ZLE_LINE_ABORTED",
    "ZLE_REMOVE_SUFFIX_CHARS", "ZLE_RPROMPT_INDENT", "ZLE_SPACE_SUFFIX_CHARS", "ZLE_STATE",
    "CORRECT_IGNORE", "CORRECT_IGNORE_FILE", "PERIOD", "PROMPT_EOL_MARK", "SPROMPT",
    # zsh module parameters
    "aliases", "builtins", "commands", "dirstack", "dis_aliases", "dis_builtins", "dis_functions",
    "dis_functions_source", "dis_galiases", "dis_patchars", "dis_reswords", "dis_saliases",
    "epochtime", "errnos", "funcfiletrace", "funcsourcetrace", "funcstack", "functions",
    "functions_source", "functrace", "galiases", "history", "historywords", "jobdirs",
    "jobstates", "jobtexts", "keymaps", "langinfo", "mapfile", "modules", "nameddirs", "options",
    "parameters", "patchars", "reswords", "saliases", "signals", "sysparams", "termcap",
    "terminfo", "userdirs", "usergroups", "widgets", "zcurses_attrs", "ZCURSES_COLOR_PAIRS",
    "zcurses_colors", "ZCURSES_COLORS", "zcurses_keycodes", "zcurses_windows", "ZFTP_PREFS",
    "ZFTP_SESSION", "ZFTP_TMOUT", "ZFTP_VERBOSE", "zle_bracketed_paste", "zsh_scheduled_events",
    "BUFFER", "BUFFERLINES", "CONTEXT", "CURSOR", "CUTBUFFER", "HISTNO", "KEYMAP", "KILLRING",
    "killring", "LASTABORTEDSEARCH", "LASTSEARCH", "LASTWIDGET", "LBUFFER", "MARK", "NUMERIC",
    "PENDING", "PREBUFFER", "PREDISPLAY", "POSTDISPLAY", "RBUFFER", "REGION_ACTIVE",
    "region_highlight", "UNDO_CHANGE_NO", "UNDO_LIMIT_NO", "WIDGET", "WIDGETFUNC", "WIDGETSTYLE",
    "YANK_ACTIVE", "YANK_END", "YANK_START", "ZLE_RECURSIVE", "SECONDS", "RANDOM",
})


# ---- Wrappers: programs that run the command given in their arguments ----


@dataclass(frozen=True, slots=True)
class WrapperSpec:
    """How a wrapper's arguments lead to the command it runs.

    ``value_opts`` take a separate value. ``positional`` arguments come after the options and
    before the command (``timeout 5``, ``chroot DIR``). ``strict``: an option not in ``flags`` or
    ``value_opts`` (and without ``=``) is read both as a flag and as taking the next word, and both
    readings are scanned; a wrapper that is not strict reads it as a flag only. ``text_opts`` take a
    shell command string (``npx -c``); with ``all_text`` every non-option argument is one
    (``hyperfine``). ``cwd_opts`` change the directory the command runs in. ``command_opts``: the
    command starts after one of these options and nowhere else (``nix develop -c``).
    ``positional_is_cwd``: the positional argument is the directory the command runs in."""

    value_opts: frozenset[str] = frozenset()
    positional: int = 0
    strict: bool = True
    flags: frozenset[str] = frozenset()
    text_opts: frozenset[str] = frozenset()
    all_text: bool = False
    cwd_opts: frozenset[str] = frozenset()
    command_opts: frozenset[str] = frozenset()
    positional_is_cwd: bool = False


def _f(*names: str) -> frozenset[str]:
    return frozenset(names)


_UV_RUN = WrapperSpec(
    value_opts=_f(
        "--with", "--with-editable", "--with-requirements", "--python", "-p", "--project",
        "--directory", "--package", "--extra", "--group", "--only-group", "--no-group", "--env-file",
        "--index", "--default-index", "--index-url", "--extra-index-url", "--find-links", "-f",
        "--config-file", "--cache-dir", "--color", "--exclude-newer", "--index-strategy",
        "--keyring-provider", "--resolution", "--prerelease", "--link-mode", "--refresh-package",
        "--reinstall-package", "--upgrade-package", "-P", "--python-platform", "--from",
        "--constraints", "--overrides", "--build-constraints",
    ),
    flags=_f(
        "--frozen", "--no-sync", "--offline", "--quiet", "-q", "-qq", "-v", "-vv", "--verbose",
        "--locked", "--isolated", "--all-extras", "--all-packages", "--all-groups", "--no-dev",
        "--dev", "--active", "--no-project", "--no-config", "--no-cache", "--native-tls",
        "--no-progress", "--refresh", "--reinstall", "--upgrade", "-U", "--compile-bytecode",
        "--no-build-isolation", "--exact", "--inexact", "--no-editable", "--no-env-file",
        "--script", "-s", "--gui-script", "--module", "-m", "--no-python-downloads", "--preview",
        "--no-default-groups", "--no-extra", "--no-binary", "--no-build", "-n",
    ),
    cwd_opts=_f("--directory", "--project"),
)
_NPM_EXEC = WrapperSpec(
    value_opts=_f("-p", "--package", "-w", "--workspace"),
    flags=_f("-y", "--yes", "--no", "-q", "--quiet", "-s", "--silent", "-ws", "--workspaces"),
    text_opts=_f("-c", "--call"),
)
_PACKAGE_RUN = WrapperSpec(flags=_f("-q", "--quiet", "-v", "--verbose", "-vv", "-vvv", "-n",
                                    "--no-interaction", "--no-ansi", "--ansi"))
_CONDA_RUN = WrapperSpec(
    value_opts=_f("-n", "--name", "-p", "--prefix", "--cwd"),
    flags=_f("--no-capture-output", "--live-stream", "-v", "--verbose", "--debug-wrapper-scripts"),
    cwd_opts=_f("--cwd"),
)
_NPX = WrapperSpec(
    value_opts=_f("-p", "--package"),
    flags=_f("-y", "--yes", "--no", "-q", "--quiet", "--no-install", "--ignore-existing"),
    text_opts=_f("-c", "--call"),
)

# Wrappers known before this table existed keep reading unknown options as flags.
WRAPPERS: dict[str, WrapperSpec] = {
    "command": WrapperSpec(strict=False),
    "builtin": WrapperSpec(strict=False),
    "exec": WrapperSpec(value_opts=_f("-a"), strict=False),
    "nohup": WrapperSpec(strict=False),
    "time": WrapperSpec(strict=False),
    "nice": WrapperSpec(value_opts=_f("-n", "--adjustment"), strict=False),
    "gnice": WrapperSpec(value_opts=_f("-n", "--adjustment"), strict=False),
    "stdbuf": WrapperSpec(
        value_opts=_f("-i", "-o", "-e", "--input", "--output", "--error"), strict=False
    ),
    "setsid": WrapperSpec(strict=False),
    "busybox": WrapperSpec(strict=False),
    "chronic": WrapperSpec(strict=False),
    "coproc": WrapperSpec(strict=False),
    "noglob": WrapperSpec(strict=False),
    "nocorrect": WrapperSpec(strict=False),
    "caffeinate": WrapperSpec(value_opts=_f("-t", "-w"), strict=False),
    "ionice": WrapperSpec(
        value_opts=_f("-c", "-n", "-p", "-P", "-u", "--class", "--classdata"), strict=False
    ),
    "unbuffer": WrapperSpec(strict=False),
    "timeout": WrapperSpec(
        value_opts=_f("-s", "--signal", "-k", "--kill-after"), positional=1, strict=False
    ),
    "gtimeout": WrapperSpec(
        value_opts=_f("-s", "--signal", "-k", "--kill-after"), positional=1, strict=False
    ),
    "chrt": WrapperSpec(positional=1, strict=False),
    # zsh's precommand modifier `-` (run with a login-shell argv[0]).
    "-": WrapperSpec(),
    "uvx": WrapperSpec(value_opts=_UV_RUN.value_opts, flags=_UV_RUN.flags),
    "npx": _NPX,
    "bunx": WrapperSpec(flags=_f("--bun")),
    "arch": WrapperSpec(
        value_opts=_f("-arch", "-e", "-d"),
        flags=_f("-x86_64", "-arm64", "-arm64e", "-i386", "-32", "-64", "-c", "-h"),
    ),
    "strace": WrapperSpec(
        value_opts=_f("-o", "-e", "-p", "-s", "-u", "-E", "-a", "-b", "-I", "-O", "-P", "-S", "-X"),
        flags=_f("-f", "-ff", "-c", "-C", "-t", "-tt", "-ttt", "-T", "-v", "-V", "-x", "-xx", "-y",
                 "-yy", "-q", "-qq", "-w", "-z", "-Z", "-k", "-r", "-d", "-D", "-i", "-n", "-F"),
    ),
    "ltrace": WrapperSpec(
        value_opts=_f("-o", "-e", "-p", "-s", "-u", "-n", "-a", "-A", "-D", "-L", "-l", "-x"),
        flags=_f("-f", "-c", "-C", "-S", "-t", "-tt", "-ttt", "-T", "-i", "-r", "-b", "-w"),
    ),
    "xvfb-run": WrapperSpec(value_opts=_f("-n", "-s", "-e", "-f", "-p", "-w", "-l"),
                            flags=_f("-a")),
    "valgrind": WrapperSpec(flags=_f("-q", "-v")),
    "fakeroot": WrapperSpec(value_opts=_f("-l", "-s", "-i", "-b"), flags=_f("-u")),
    "faketime": WrapperSpec(positional=1, flags=_f("-f", "-m")),
    "torsocks": WrapperSpec(value_opts=_f("-u", "-p", "-a", "-P", "-i"), flags=_f("-d", "-q")),
    "proxychains": WrapperSpec(value_opts=_f("-f"), flags=_f("-q")),
    "proxychains4": WrapperSpec(value_opts=_f("-f"), flags=_f("-q")),
    "dumb-init": WrapperSpec(value_opts=_f("-r", "--rewrite"),
                             flags=_f("-c", "--single-child", "-v", "--verbose")),
    "tini": WrapperSpec(value_opts=_f("-p", "-e"), flags=_f("-s", "-v", "-g", "-w", "-vv")),
    "unshare": WrapperSpec(
        value_opts=_f("-S", "-G", "--setuid", "--setgid", "-R", "-w"),
        flags=_f("-m", "-u", "-i", "-n", "-p", "-U", "-C", "-T", "-r", "-f", "--fork",
                 "--mount-proc", "--map-root-user", "--map-current-user", "-c"),
    ),
    "chroot": WrapperSpec(positional=1, value_opts=_f("--userspec", "--groups"),
                          positional_is_cwd=True),
    "taskset": WrapperSpec(positional=1, flags=_f("-a", "-c", "--all-tasks", "--cpu-list")),
    "numactl": WrapperSpec(value_opts=_f("-C", "-N", "-m", "-p", "-i", "--physcpubind",
                                         "--cpunodebind", "--membind", "--preferred",
                                         "--interleave")),
    "firejail": WrapperSpec(flags=_f("--quiet", "--noprofile")),
    "sandbox-exec": WrapperSpec(value_opts=_f("-f", "-n", "-p", "-D")),
    "xcrun": WrapperSpec(value_opts=_f("--sdk", "--toolchain"),
                         flags=_f("-v", "-l", "-n", "-k", "-r", "--verbose", "--log")),
    "dotenv": WrapperSpec(value_opts=_f("-e", "-c", "-v", "-f"), flags=_f("-o", "--override")),
    "watchexec": WrapperSpec(
        value_opts=_f("-e", "-w", "-i", "-f", "-d", "--exts", "--watch", "--ignore", "--filter",
                      "--debounce", "--shell", "--signal"),
        flags=_f("-r", "-c", "-n", "-p", "-N", "--restart", "--clear", "--postpone"),
    ),
    "entr": WrapperSpec(flags=_f("-a", "-c", "-d", "-n", "-p", "-r", "-z", "-cc"),
                        text_opts=_f("-s")),
    "nix-shell": WrapperSpec(value_opts=_f("-p", "--packages", "-I", "-A", "--attr"),
                             flags=_f("--pure", "-v", "--quiet"),
                             text_opts=_f("--run", "--command")),
    "hyperfine": WrapperSpec(
        value_opts=_f("-w", "--warmup", "-r", "--runs", "-m", "--min-runs", "-M", "--max-runs",
                      "-p", "--prepare", "-c", "--cleanup", "-L", "--parameter-list", "-P",
                      "--parameter-scan", "-s", "--style", "-S", "--shell", "-n", "--command-name",
                      "--export-json", "--export-csv", "--export-markdown", "-u", "--time-unit"),
        flags=_f("-i", "--ignore-failure", "-N", "--show-output"),
        text_opts=_f("-p", "--prepare", "-c", "--cleanup"),
        all_text=True,
    ),
}

# Wrappers named by two words: the program and its subcommand.
WRAPPER_PAIRS: dict[tuple[str, str], WrapperSpec] = {
    ("uv", "run"): _UV_RUN,
    ("poetry", "run"): _PACKAGE_RUN,
    ("pipenv", "run"): _PACKAGE_RUN,
    ("pdm", "run"): _PACKAGE_RUN,
    ("hatch", "run"): _PACKAGE_RUN,
    ("rye", "run"): _PACKAGE_RUN,
    ("pipx", "run"): WrapperSpec(value_opts=_f("--spec", "--python", "--pip-args"),
                                 flags=_f("--no-cache", "--verbose", "-v", "-q", "--quiet")),
    ("conda", "run"): _CONDA_RUN,
    ("mamba", "run"): _CONDA_RUN,
    ("micromamba", "run"): _CONDA_RUN,
    ("pixi", "run"): WrapperSpec(value_opts=_f("-e", "--environment", "--manifest-path"),
                                 flags=_f("--frozen", "--locked", "-v", "-q")),
    ("mise", "exec"): WrapperSpec(value_opts=_f("-C", "--cd", "-j", "--jobs"),
                                  flags=_f("--raw", "-y", "--yes"), cwd_opts=_f("-C", "--cd")),
    ("mise", "x"): WrapperSpec(value_opts=_f("-C", "--cd", "-j", "--jobs"),
                               flags=_f("--raw", "-y", "--yes"), cwd_opts=_f("-C", "--cd")),
    ("asdf", "exec"): WrapperSpec(),
    ("pyenv", "exec"): WrapperSpec(),
    ("rbenv", "exec"): WrapperSpec(),
    ("nodenv", "exec"): WrapperSpec(),
    ("devbox", "run"): WrapperSpec(value_opts=_f("-c", "--config"), flags=_f("-q", "--quiet")),
    ("bundle", "exec"): WrapperSpec(value_opts=_f("--gemfile"),
                                    flags=_f("--keep-file-descriptors")),
    # The positional argument is the directory the command runs in.
    ("direnv", "exec"): WrapperSpec(positional=1, positional_is_cwd=True),
    ("pnpm", "exec"): WrapperSpec(flags=_f("-r", "--recursive", "--parallel", "-c", "--shell-mode")),
    ("pnpm", "dlx"): WrapperSpec(value_opts=_f("--package"), flags=_f("-s", "--silent")),
    ("yarn", "exec"): WrapperSpec(),
    ("yarn", "dlx"): WrapperSpec(value_opts=_f("-p", "--package"), flags=_f("-q", "--quiet")),
    ("nix", "develop"): WrapperSpec(command_opts=_f("-c", "--command")),
    ("op", "run"): WrapperSpec(value_opts=_f("--env-file"), flags=_f("--no-masking")),
    ("aws-vault", "exec"): WrapperSpec(positional=1),
    ("doppler", "run"): WrapperSpec(value_opts=_f("-p", "-c", "--project", "--config")),
    ("launchctl", "asuser"): WrapperSpec(positional=1),
    ("launchctl", "bsexec"): WrapperSpec(positional=1),
}

# Wrappers read only to add refusals (bash_hard_deny._scan_added_wrapper): the command behind one is
# checked, but the line's other checks still see the wrapper as an unknown command.
_LINUX_ARCH = WrapperSpec(flags=_f("-R", "-B", "-F", "-I", "-L", "-S", "-T", "-X", "-Z", "-3", "-v"))
ADDED_WRAPPERS: dict[str, WrapperSpec] = {
    "gnohup": WRAPPERS["nohup"],
    "gstdbuf": WRAPPERS["stdbuf"],
    "gtime": WrapperSpec(value_opts=_f("-o", "--output", "-f", "--format"),
                         flags=_f("-v", "-a", "-p", "-q", "--verbose", "--append", "--portability")),
    "toybox": WrapperSpec(),
    "linux32": _LINUX_ARCH,
    "linux64": _LINUX_ARCH,
    "prlimit": WrapperSpec(value_opts=_f("-p", "--pid", "-o", "--output")),
    "nsenter": WrapperSpec(
        value_opts=_f("-t", "--target", "-S", "--setuid", "-G", "--setgid"),
        flags=_f("-a", "--all", "-m", "--mount", "-u", "--uts", "-i", "--ipc", "-n", "--net", "-p",
                 "--pid", "-C", "--cgroup", "-U", "--user", "-T", "--time", "-F", "--no-fork", "-r",
                 "--root", "-w", "--wd", "-Z", "-e", "--env", "--preserve-credentials"),
        cwd_opts=_f("-r", "--root", "-w", "--wd"),
    ),
    "systemd-inhibit": WrapperSpec(value_opts=_f("--what", "--who", "--why", "--mode"),
                                   flags=_f("--list", "--no-pager", "--no-legend")),
    "cgexec": WrapperSpec(value_opts=_f("-g"), flags=_f("--sticky")),
    "rlwrap": WrapperSpec(
        value_opts=_f("-b", "-C", "-D", "-f", "-g", "-H", "-l", "-M", "-O", "-P", "-q", "-s", "-S",
                      "-t", "-w", "-z"),
        flags=_f("-a", "-A", "-c", "-e", "-E", "-i", "-I", "-m", "-n", "-N", "-o", "-p", "-r", "-R",
                 "-U", "-W", "-X"),
    ),
    "lockf": WrapperSpec(positional=1, value_opts=_f("-t"), flags=_f("-k", "-n", "-p", "-s", "-w")),
    "envdir": WrapperSpec(positional=1),
}
ADDED_WRAPPER_PAIRS: dict[tuple[str, str], WrapperSpec] = {
    ("npm", "exec"): _NPM_EXEC,
    ("npm", "x"): _NPM_EXEC,
    ("nix", "shell"): WrapperSpec(command_opts=_f("-c", "--command")),
    ("nix", "run"): WrapperSpec(command_opts=_f("--")),
    ("tox", "exec"): WrapperSpec(command_opts=_f("--")),
    ("tox", "e"): WrapperSpec(command_opts=_f("--")),
}
