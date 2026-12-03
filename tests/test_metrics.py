"""Spec for hit_at_k. Read each test name: it says what the rule is."""

from fixes_finder.eval.metrics import accuracy_at_k, hit_at_k
from fixes_finder.eval.report import BEYOND_BLAME, JUDGED_WRONG, NO_ANSWER, classify_miss


def test_first_guess_right_is_a_hit_at_1() -> None:
    assert hit_at_k(["aaa", "bbb"], ["aaa"], k=1) is True


def test_second_guess_right_is_not_a_hit_at_1() -> None:
    assert hit_at_k(["aaa", "bbb"], ["bbb"], k=1) is False


def test_second_guess_right_is_a_hit_at_3() -> None:
    assert hit_at_k(["aaa", "bbb", "ccc"], ["bbb"], k=3) is True


def test_any_of_several_targets_counts() -> None:
    assert hit_at_k(["ccc"], ["aaa", "ccc"], k=1) is True


def test_no_predictions_is_a_miss() -> None:
    assert hit_at_k([], ["aaa"], k=3) is False


def test_accuracy_is_fraction_of_hits() -> None:
    results = [(["a"], ["a"]), (["b"], ["x"]), (["c"], ["c"]), (["d"], ["y"])]
    assert accuracy_at_k(results, k=1) == 0.5


def test_classify_miss() -> None:
    assert classify_miss([], ["t"], {"t"}) == NO_ANSWER
    assert classify_miss(["a"], ["t"], {"a", "t"}) == JUDGED_WRONG  # blame saw it, wrong pick
    assert classify_miss(["a"], ["t"], {"a"}) == BEYOND_BLAME  # blame never saw it
