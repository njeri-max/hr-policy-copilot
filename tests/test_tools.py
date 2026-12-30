from datetime import date

import pytest
from pydantic import ValidationError

from app.tools import TOOLS, completed_months, easter, public_holidays, run_tool


@pytest.mark.parametrize(
    ("start", "end", "months"),
    [
        ("2026-01-01", "2026-12-31", 12),
        ("2026-01-01", "2026-06-30", 6),
        ("2026-01-01", "2026-06-29", 5),
        ("2026-03-15", "2026-04-14", 1),
        ("2026-03-15", "2026-04-13", 0),
        ("2026-01-31", "2026-02-28", 1),
    ],
)
def test_completed_months(start, end, months):
    assert completed_months(date.fromisoformat(start), date.fromisoformat(end)) == months


@pytest.mark.parametrize(
    ("year", "day"), [(2024, (3, 31)), (2025, (4, 20)), (2026, (4, 5)), (2027, (3, 28))]
)
def test_easter(year, day):
    assert easter(year) == date(year, *day)


@pytest.mark.parametrize(
    ("arguments", "balance"),
    [
        ({"start_date": "2020-05-01", "as_of": "2026-12-31"}, 21),
        ({"start_date": "2020-05-01", "as_of": "2026-06-30", "days_taken": 4}, 6.5),
        ({"start_date": "2026-03-01", "as_of": "2026-06-30"}, 7),
        ({"start_date": "2020-05-01", "as_of": "2026-01-31", "days_taken": 3}, -1.25),
        ({"start_date": "2020-05-01", "as_of": "2026-03-31", "days_carried_over": 5}, 10.25),
        ({"start_date": "2020-05-01", "as_of": "2026-04-30", "days_carried_over": 5}, 7),
    ],
)
def test_leave_balance(policies, arguments, balance):
    result = run_tool(policies, "annual_leave_balance", arguments)
    assert result.values["balance_days"] == balance


@pytest.mark.parametrize(
    ("first", "last", "days"),
    [
        ("2026-04-01", "2026-04-07", 3),  # Good Friday and Easter Monday
        ("2026-12-24", "2027-01-04", 6),  # crosses the year; Christmas and New Year on Fridays
        ("2026-08-08", "2026-08-09", 0),  # a weekend
        ("2028-01-03", "2028-01-03", 1),
        ("2027-10-11", "2027-10-11", 0),  # 10 October 2027 is a Sunday
    ],
)
def test_working_days(policies, first, last, days):
    result = run_tool(policies, "count_working_days", {"first_day": first, "last_day": last})
    assert result.values["working_days"] == days


def test_christmas_on_sunday_moves_past_boxing_day(policies):
    holidays = public_holidays(2033, policies.facts["fixed_holidays"].value)
    assert date(2033, 12, 25).weekday() == 6
    assert date(2033, 12, 27) in holidays


@pytest.mark.parametrize(
    ("arguments", "payable", "over"),
    [
        ({"category": "meals", "amount_kes": 4500}, 4500, 0),
        ({"category": "meals", "amount_kes": 5000.5}, 4500, 500.5),
        ({"category": "hotel", "amount_kes": 30000, "units": 2}, 28000, 2000),
    ],
)
def test_expense(policies, arguments, payable, over):
    values = run_tool(policies, "check_expense", arguments).values
    assert (values["reimbursable_kes"], values["over_limit_kes"]) == (payable, over)


@pytest.mark.parametrize(
    ("cost", "left", "due"),
    [
        (120_000, "2026-01-10", 120_000),
        (120_000, "2026-07-10", 60_000),
        (120_000, "2026-07-09", 70_000),
        (120_000, "2027-01-10", 0),
        (50_000, "2026-02-10", 0),
    ],
)
def test_training_repayment(policies, cost, left, due):
    arguments = {"course_cost_kes": cost, "completed_on": "2026-01-10", "leaving_on": left}
    assert run_tool(policies, "training_repayment", arguments).values["repay_kes"] == due


@pytest.mark.parametrize(
    ("name", "arguments"),
    [
        ("annual_leave_balance", {"start_date": "2026-05-01", "as_of": "2026-04-01"}),
        ("count_working_days", {"first_day": "2026-05-02", "last_day": "2026-05-01"}),
        ("count_working_days", {"first_day": "2026-05-02", "last_day": "2028-05-01"}),
        ("check_expense", {"category": "flights", "amount_kes": 1}),
    ],
)
def test_invalid_input(policies, name, arguments):
    with pytest.raises(ValidationError):
        run_tool(policies, name, arguments)


def test_every_tool_cites_real_clauses(policies):
    samples = {
        "annual_leave_balance": {
            "start_date": "2026-01-01",
            "as_of": "2026-02-01",
            "days_carried_over": 1,
        },
        "count_working_days": {"first_day": "2026-01-01", "last_day": "2026-01-02"},
        "check_expense": {"category": "hotel", "amount_kes": 1},
        "mileage_claim": {"kilometres": 1},
        "training_repayment": {
            "course_cost_kes": 1,
            "completed_on": "2026-01-01",
            "leaving_on": "2026-01-01",
        },
    }
    assert samples.keys() == TOOLS.keys()
    for name, arguments in samples.items():
        cited = run_tool(policies, name, arguments).clauses
        assert cited
        assert set(cited) <= policies.clauses.keys()
