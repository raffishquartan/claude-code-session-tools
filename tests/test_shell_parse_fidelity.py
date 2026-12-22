"""hooks.shell_parse: expansion records, heredoc bodies, line continuations, glued groups and zsh
flag forms (change close-hard-deny-gaps, design D2)."""
from __future__ import annotations

import pytest

from hooks.shell_parse import DYNAMIC, Expansion, ShellParseError, split_commands

NL = "\\\n"  # a backslash-newline line continuation


def _words(text: str) -> list[list[str]]:
    return [[w.value for w in cmd.words] for cmd in split_commands(text)]


def _expansions(text: str) -> list[Expansion]:
    return [e for cmd in split_commands(text) for w in cmd.words for e in w.expansions]


@pytest.mark.parametrize(("text", "expected"), [
    ("echo $X", [Expansion("param", "X", "")]),
    ("echo ${X}", [Expansion("param", "X", "")]),
    ("echo ${X:-d}", [Expansion("param", "X", ":-d")]),
    ("echo ${X/a/b}", [Expansion("param", "X", "/a/b")]),
    ("echo ${!X}", [Expansion("param", "X", "!")]),
    ("echo ${(e)X}", [Expansion("param", "X", "(e)")]),
    ("echo ${~X}", [Expansion("param", "X", "~")]),
    ("echo $~X", [Expansion("param", "X", "~")]),
    ("echo $=X", [Expansion("param", "X", "=")]),
    ("echo $^X", [Expansion("param", "X", "^")]),
    ("echo ${X@P}", [Expansion("param", "X", "@P")]),
    ("echo $1 $_ $@", [Expansion("special", "1", ""), Expansion("special", "_", ""),
                       Expansion("special", "@", "")]),
    ("echo $(ls)", [Expansion("command", "", "")]),
    ("echo `ls`", [Expansion("command", "", "")]),
    ("diff <(ls) x", [Expansion("command", "", "")]),
    ("source =(ls)", [Expansion("command", "", "")]),
    ("echo $((1+2))", [Expansion("arith", "", "")]),
])
def test_each_expansion_is_recorded(text: str, expected: list[Expansion]) -> None:
    assert _expansions(text) == expected


def test_transformed_marks_operators_other_than_a_plain_default() -> None:
    assert not Expansion("param", "X", "").transformed
    assert not Expansion("param", "X", ":-d").transformed
    assert not Expansion("param", "X", "-d").transformed
    assert Expansion("param", "X", "/a/b").transformed
    assert Expansion("param", "X", "~").transformed


def test_split_risk_marks_unquoted_expansions_only() -> None:
    (cmd,) = split_commands('echo $X "$Y" pre$Z')
    assert [w.split_risk for w in cmd.words] == [False, True, False, True]


def test_a_literal_nul_is_an_unknown_expansion() -> None:
    assert _expansions("echo a\x00b") == [Expansion("unknown", "", "")]


def test_unbraced_zsh_flags_make_the_command_word_dynamic() -> None:
    (cmd,) = split_commands("$~X -rf x")
    assert cmd.words[0].value == DYNAMIC


def test_heredoc_bodies_are_kept_on_their_command() -> None:
    cmds = split_commands("cat <<'EOF' > s.sh\necho $(ls)\nEOF\nbash s.sh")
    assert cmds[0].heredocs[0].body == "echo $(ls)\n"
    assert not cmds[0].heredocs[0].expands
    assert cmds[1].heredocs == ()


def test_unquoted_heredoc_records_body_expansions() -> None:
    cmds = split_commands("bash <<EOF\necho $(cat f) $HOME\nEOF")
    doc = next(c for c in cmds if c.heredocs).heredocs[0]
    assert doc.expands
    assert [e.kind for e in doc.expansions] == ["command", "param"]


def test_commands_in_a_process_substitution_are_marked() -> None:
    cmds = split_commands("echo x > >(sh); ls")
    assert [(c.words[0].value, c.procsub) for c in cmds] == [("sh", True), ("echo", False), ("ls", False)]


@pytest.mark.parametrize(("text", "expected"), [
    (f"X=rm; ${NL}X -rf x", [["X=rm"], [DYNAMIC, "-rf", "x"]]),
    (f"${NL}'\\x72m' -rf x", [["rm", "-rf", "x"]]),
    (f'echo "${NL}X"', [["echo", DYNAMIC]]),
    (f"$C{NL}MD -rf x", [[DYNAMIC, "-rf", "x"]]),
    (f"a &{NL}& b", [["a"], ["b"]]),
])
def test_continuations_are_removed_where_bash_removes_them(text: str, expected: list[list[str]]) -> None:
    assert _words(text) == expected


def test_continuation_inside_a_redirection_operator() -> None:
    # bash reads `<\<newline><<` as `<<<`, so the next line is a command, not heredoc data.
    cmds = split_commands(f"cat <{NL}<< EOF\nrm -rf x\nEOF")
    assert [[w.value for w in c.words] for c in cmds] == [["cat"], ["rm", "-rf", "x"], ["EOF"]]
    assert cmds[0].herestrings[0].value == "EOF"


def test_continuation_before_a_process_substitution() -> None:
    assert _words(f"diff <{NL}(rm x) y") == [["rm", "x"], ["diff", DYNAMIC, "y"]]


def test_continuation_in_a_heredoc_delimiter_is_removed() -> None:
    cmds = split_commands(f"cat <<E{NL}OF\n$(rm x)\nEOF")
    assert ["rm", "x"] in [[w.value for w in c.words] for c in cmds]


def test_continuations_are_kept_in_single_quotes_ansi_c_and_comments() -> None:
    assert _words(f"echo 'a{NL}b' $'c{NL}d'") == [["echo", "a\\\nb", "c\\\nd"]]
    assert _words(f"# x {NL}rm y") == [["rm", "y"]]


def test_glued_group_is_part_of_the_word() -> None:
    (cmd,) = split_commands("ls *(.) *.txt(N)")
    assert [w.value for w in cmd.words] == ["ls", "*(.)", "*.txt(N)"]
    assert [w.glob_groups for w in cmd.words] == [(), (".",), ("N",)]


def test_glued_group_keeps_quoted_parts_out_of_its_text_and_marks_expansions() -> None:
    (cmd,) = split_commands("ls *(e:'rm x':) *($q)")
    assert cmd.words[1].glob_groups == ("e::",)
    assert cmd.words[2].glob_groups == (DYNAMIC,)


def test_function_definitions_and_arrays_are_unchanged() -> None:
    assert split_commands("f() { ls; }")[0].defines_function
    assert _words("a=(x y)") == [["a="], ["x", "y"]]


def test_unterminated_glued_group_is_an_error() -> None:
    with pytest.raises(ShellParseError):
        split_commands("ls *(e:x")


def test_a_subshell_carries_the_pipe_and_redirections_after_it() -> None:
    cmds = split_commands("(echo a; cat f) | sh")
    assert [(c.words[0].value, c.terminator, c.closes_group) for c in cmds] == [
        ("echo", ";", False), ("cat", "|", True), ("sh", "", False),
    ]
    cmds = split_commands("(base64 -d f) > s.sh; bash s.sh")
    assert [op for op, _t in cmds[0].redirects] == [">"]
    assert cmds[0].terminator == ";"


def test_a_case_statement_carries_the_pipe_after_esac() -> None:
    cmds = split_commands("case x in x) cat f;; esac | sh")
    cat = next(c for c in cmds if c.words and c.words[0].value == "cat")
    assert cat.terminator == "|" and cat.closes_group


def test_a_process_substitution_after_a_redirection_is_its_target() -> None:
    cmds = split_commands("bash s.sh < <(cat f)")
    bash = next(c for c in cmds if c.words[0].value == "bash")
    assert [w.value for w in bash.words] == ["bash", "s.sh"]
    assert bash.stdin_redirected
    assert [(op, t.expansions[0].kind) for op, t in bash.redirects] == [("<", "command")]


def test_a_reserved_word_ends_at_a_glued_paren() -> None:
    first = split_commands("for((i=0;i<3;i++)); do echo $i; done")
    assert all(not w.glob_groups for c in first for w in c.words)
