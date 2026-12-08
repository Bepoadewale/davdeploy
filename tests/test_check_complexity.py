from scripts.check_complexity import LIMIT, compare


def test_new_function_over_the_limit_fails() -> None:
    regressions, _ = compare({"fresh": LIMIT + 1}, {})
    assert regressions == [f"fresh: complexity {LIMIT + 1} is over the limit of {LIMIT}"]


def test_baselined_function_may_not_grow() -> None:
    regressions, _ = compare({"legacy": 40}, {"legacy": 39})
    assert regressions == ["legacy: complexity grew from 39 to 40"]


def test_reductions_pass_and_are_reported() -> None:
    regressions, improvements = compare({"legacy": 30}, {"legacy": 39, "fixed": 20})
    assert regressions == []
    assert improvements == ["legacy: 39 -> 30", f"fixed: 20 -> at or under {LIMIT}"]
