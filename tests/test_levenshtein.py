from cc_session_tools.lib.levenshtein import distance


def test_distance_identical_strings_is_zero():
    assert distance("sandbox", "sandbox") == 0


def test_distance_one_substitution():
    assert distance("sandbox", "sandbex") == 1


def test_distance_two_substitutions():
    assert distance("sandbox", "sandbes") == 2


def test_distance_one_insertion():
    assert distance("sandbox", "sandboxx") == 1


def test_distance_one_deletion():
    assert distance("sandbox", "andbox") == 1


def test_distance_empty_to_word():
    assert distance("", "sandbox") == 7


def test_distance_word_to_empty():
    assert distance("sandbox", "") == 7


def test_distance_completely_different():
    assert distance("foo", "bar") == 3


def test_distance_is_symmetric():
    assert distance("sandbex", "sandbox") == distance("sandbox", "sandbex")
