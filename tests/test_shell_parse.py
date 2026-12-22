"""Unit tests for hooks.shell_parse, the command splitter behind bash-hard-deny."""
from __future__ import annotations

import pytest

from hooks.shell_parse import DYNAMIC, ShellParseError, split_commands


def _values(text: str) -> list[list[str]]:
    return [[w.value for w in cmd.words] for cmd in split_commands(text)]


def test_separators_split_commands() -> None:
    assert _values("a 1; b && c || d | e & f\ng") == [
        ["a", "1"], ["b"], ["c"], ["d"], ["e"], ["f"], ["g"],
    ]


def test_quotes_are_removed_and_keep_words_whole() -> None:
    assert _values("echo 'a; rm b' \"c | d\" e\\ f") == [["echo", "a; rm b", "c | d", "e f"]]


def test_ansi_c_quotes_are_decoded() -> None:
    assert _values("$'\\x72m' $'\\162m' $'a\\tb'") == [["rm", "rm", "a\tb"]]


def test_expansions_are_marked_dynamic() -> None:
    (cmd,) = split_commands('rm "$X/a" ${Y} $1')
    assert [w.dynamic for w in cmd.words] == [False, True, True, True]
    assert cmd.words[1].value == DYNAMIC + "/a"


def test_substitutions_are_parsed_recursively() -> None:
    assert _values("echo $(rm a) `rm b` \"$(rm c)\" <(rm d) ${X:-$(rm e)}") == [
        ["rm", "a"], ["rm", "b"], ["rm", "c"], ["rm", "d"], ["rm", "e"],
        ["echo", DYNAMIC, DYNAMIC, DYNAMIC, DYNAMIC, DYNAMIC],
    ]


def test_subshells_and_groups() -> None:
    assert _values("( rm a ); { rm b; }") == [["rm", "a"], ["{", "rm", "b"], ["}"]]


def test_redirection_targets_are_not_arguments() -> None:
    assert _values("rm a 2>/dev/null >out.txt &>log <in") == [["rm", "a"]]


def test_heredoc_body_is_data_unless_it_expands() -> None:
    assert _values("cat <<'EOF'\nrm -rf /\n$(rm x)\nEOF\nls") == [["cat"], ["ls"]]
    assert _values("cat <<EOF\nrm -rf /\n$(rm x)\nEOF") == [["cat"], ["rm", "x"]]


def test_comments_are_skipped() -> None:
    assert _values("ls # ; rm x\nrm y") == [["ls"], ["rm", "y"]]


def test_glob_mask_marks_only_unquoted_metacharacters() -> None:
    (cmd,) = split_commands("rm a*b 'c*d' ~/e {f,g}")
    assert [w.has_glob for w in cmd.words] == [False, True, False, False, False]
    assert cmd.words[3].tilde
    assert cmd.words[4].brace


@pytest.mark.parametrize("text", [
    "echo 'a", 'echo "a', "echo $(a", "echo `a", "echo ${a",
    "echo " + "$(" * 5000 + "rm x" + ")" * 5000,
    "cat <<EOF\nbody never ends\nrm x",
    "echo $((1 + 2)",
])
def test_unterminated_input_raises(text: str) -> None:
    with pytest.raises(ShellParseError):
        split_commands(text)


def test_arithmetic_shift_is_not_a_heredoc() -> None:
    assert _values("echo $((1<<2))\nrm a\n(( x = 1 << 3 ))\nrm b") == [
        ["echo", DYNAMIC], ["rm", "a"], [], ["rm", "b"],
    ]
    assert [c.arithmetic for c in split_commands("echo $((1<<2)); ls")] == [True, False]


def test_arithmetic_substitutions_are_parsed() -> None:
    assert _values("echo $(( $(rm a) + 1 ))") == [["rm", "a"], ["echo", DYNAMIC]]


def test_heredoc_delimiter_is_not_expanded() -> None:
    assert _values("cat <<$X\nhello\n$X\nrm a") == [["cat"], ["rm", "a"]]


def test_unrepresentable_ansi_c_escapes_are_dynamic() -> None:
    (cmd,) = split_commands("rm $'\\UFFFFFFFF' $'\\ud800'")
    assert [w.dynamic for w in cmd.words] == [False, True, True]


def test_heredoc_and_stdin_flags() -> None:
    heredoc, redirected, plain = split_commands("bash <<EOF\nx\nEOF\nbash < f\nbash")
    assert heredoc.has_heredoc and not heredoc.stdin_redirected
    assert redirected.stdin_redirected and not redirected.has_heredoc
    assert not plain.has_heredoc and not plain.stdin_redirected


def test_commands_report_the_subshell_they_run_in() -> None:
    top, group, after = split_commands("a; (b); c")
    assert top.subshell == after.subshell == ()
    assert len(group.subshell) == 1


def test_each_substitution_and_group_is_its_own_subshell() -> None:
    commands = split_commands('(a; (b)); echo "$(c)" `d` <(e) <<X\n$(f)\nX\n{ g; }')
    by_name = {
        next(w.value for w in cmd.words if w.value != "{"): cmd.subshell for cmd in commands
    }
    assert by_name["echo"] == by_name["g"] == ()
    assert by_name["b"][:1] == by_name["a"]
    assert len(by_name["b"]) == 2
    inner = [by_name[n] for n in "acdef"]
    assert all(len(s) == 1 for s in inner)
    assert len(set(inner)) == len(inner)


# ---- Positions, terminators and redirections (used by bash-hard-deny's readable shapes) ----


def test_top_level_word_spans_index_the_text() -> None:
    text = 'CMD="a b"; for i in 1 2; do $CMD; ${CMD} x; done'
    for cmd in split_commands(text):
        for word in cmd.words:
            assert word.span is not None
            start, end = word.span
            assert text[start:end] == word.raw


@pytest.mark.parametrize(
    "text, terminators",
    [
        ("a; b && c || d | e |& f & g\nh", [";", "&&", "||", "|", "|&", "&", "\n", ""]),
        ("( a; b )", [";", ""]),
        ("a;; b", [";;", ""]),
    ],
)
def test_each_command_records_its_terminator(text: str, terminators: list[str]) -> None:
    assert [cmd.terminator for cmd in split_commands(text)] == terminators


def _redirects(text: str) -> list[list[tuple[str, str]]]:
    return [[(op, w.value) for op, w in cmd.redirects] for cmd in split_commands(text)]


def test_redirections_are_recorded_with_their_targets() -> None:
    assert _redirects("a >/dev/null 2>&1 >&f < in >> out &> both <<< here") == [[
        (">", "/dev/null"), (">&", "1"), (">&", "f"), ("<", "in"), (">>", "out"),
        ("&>", "both"), ("<<<", "here"),
    ]]


def test_heredoc_redirection_is_recorded() -> None:
    assert _redirects("cat <<'EOF' > s.sh\nbody\nEOF") == [[("<<", "EOF"), (">", "s.sh")]]


def test_a_substitution_in_a_target_does_not_take_the_outer_redirections() -> None:
    cmds = split_commands("a > /dev/null 2> $(b) c")
    inner, outer = cmds
    assert [w.value for w in inner.words] == ["b"] and inner.redirects == ()
    assert [op for op, _w in outer.redirects] == [">", ">"]


def test_redirect_on_a_closing_keyword_belongs_to_it() -> None:
    cmds = split_commands("{ true; make x; } < f")
    assert [w.value for w in cmds[-1].words] == ["}"]
    assert [op for op, _w in cmds[-1].redirects] == ["<"]
