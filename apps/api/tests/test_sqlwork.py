import asyncio

from pamoq import sqlwork


def test_position_is_one_based():
    assert sqlwork.position("SELECT a\nFROM t", 9) == (2, 1)
    assert sqlwork.position("SELECT a", 7) == (1, 8)


def test_syntax_error_points_at_the_word():
    res, checked = asyncio.run(sqlwork.check("unused", "SELECT branch\nFORM sales", "t_x", {"sales"}, set()))
    p = res.problems[0]
    assert not res.ok and checked is None and p.line == 2 and "FORM sales"[p.col - 1:].startswith(("FORM", "sales"))


def test_blocked_function_is_located():
    res, _ = asyncio.run(sqlwork.check("unused", "SELECT pg_sleep(5)", "t_x", {"sales"}, set()))
    assert res.problems[0].kind == "safety" and res.problems[0].col == 8


def test_writes_are_refused():
    res, _ = asyncio.run(sqlwork.check("unused", "DELETE FROM sales", "t_x", {"sales"}, set()))
    assert not res.ok and "Only SELECT" in res.problems[0].message
