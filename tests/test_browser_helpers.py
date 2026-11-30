"""Browser helpers that need no browser: time parsing, LinkedIn budget, challenge rule."""

from datetime import UTC, datetime, timedelta

import pytest

from jobagent.agents.scout.timeparse import parse_relative
from jobagent.browser.budget import BudgetExhausted, LinkedInBudget
from jobagent.browser.session import is_challenge

NOW = datetime(2026, 11, 30, 6, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("text", "ago"),
    [
        ("3h", timedelta(hours=3)),
        ("2d •", timedelta(days=2)),
        ("1w • Edited", timedelta(weeks=1)),
        ("3mo", timedelta(days=90)),
        ("Just now", timedelta(0)),
        ("Posted 3d ago", timedelta(days=3)),
        ("5 Days Ago", timedelta(days=5)),
        ("30+ days ago", timedelta(days=30)),
        (
            "Product Manager | Acme | 5-8 Yrs | Bengaluru | Posted 4d ago | Explore more roles",
            timedelta(days=4),
        ),
    ],
)
def test_parse_relative(text, ago):
    assert parse_relative(text, NOW) == NOW - ago


def test_parse_relative_ignores_durations_in_long_text():
    card = "Product Manager, Acme. Needs 6 months of fintech exposure, 5 years total. Apply now please."
    assert parse_relative(card, NOW) is None
    assert parse_relative(None) is None


def test_budget_sessions_and_views(tmp_path):
    path = tmp_path / "b.json"
    b = LinkedInBudget(max_sessions=2, max_views=3, path=path)
    b.view()
    b.view()
    assert (b.sessions, b.views) == (1, 2)
    # a second scan the same day is a second session and shares the view budget
    b2 = LinkedInBudget(max_sessions=2, max_views=3, path=path)
    b2.view()
    with pytest.raises(BudgetExhausted):
        b2.view()
    b3 = LinkedInBudget(max_sessions=2, max_views=10, path=path)
    with pytest.raises(BudgetExhausted, match="sessions"):
        b3.view()


def test_budget_resets_on_a_new_day(tmp_path):
    path = tmp_path / "b.json"
    path.write_text('{"date": "2000-01-01", "sessions": 2, "views": 60}')
    b = LinkedInBudget(path=path)
    b.view()
    assert (b.sessions, b.views) == (1, 1)


def test_challenge_rule():
    assert is_challenge("Let's do a quick security check", False)
    assert is_challenge("", True)
    assert is_challenge("Access Denied. Reference #18.bdf", False)
    long_jd = "Product Manager, Trust & Safety. Detect unusual activity in payments. " * 60
    assert not is_challenge(long_jd, False)
    assert not is_challenge("x" * 3000, True)  # invisible reCAPTCHA on a normal page
