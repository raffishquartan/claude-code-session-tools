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
