"""Deterministic calculators. The model picks one; it never does the arithmetic.

Every policy number comes from `PolicySet.facts`, and every result lists the clauses it used.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.policies import PolicySet

Day = Annotated[date, Field(ge=date(2000, 1, 1), le=date(2100, 12, 31))]


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class LeaveInput(_Input):
    start_date: Day = Field(description="Date the employee joined, YYYY-MM-DD")
    as_of: Day = Field(description="Calculate the balance on this date, YYYY-MM-DD")
    days_taken: float = Field(0, ge=0, le=366, description="Leave days taken this leave year")
    days_carried_over: float = Field(
        0, ge=0, le=5, description="Days carried in from last leave year"
    )

    @model_validator(mode="after")
    def _ordered(self) -> "LeaveInput":
        if self.as_of < self.start_date:
            raise ValueError("The balance date must not be before the joining date.")
        return self


class WorkingDaysInput(_Input):
    first_day: Day = Field(description="First day away, YYYY-MM-DD")
    last_day: Day = Field(description="Last day away, inclusive, YYYY-MM-DD")

    @model_validator(mode="after")
    def _ordered(self) -> "WorkingDaysInput":
        if self.last_day < self.first_day:
            raise ValueError("The last day must not be before the first day.")
        if (self.last_day - self.first_day).days > 366:
            raise ValueError("The period must be a year or less.")
        return self


class ExpenseInput(_Input):
    category: Literal["meals", "hotel"] = Field(description="Type of expense, within Kenya")
    amount_kes: float = Field(gt=0, le=100_000_000, description="Total spent in KES")
    units: int = Field(1, ge=1, le=366, description="Number of days (meals) or nights (hotel)")


class MileageInput(_Input):
    kilometres: float = Field(gt=0, le=100_000, description="Business distance in own car")


class RepaymentInput(_Input):
    course_cost_kes: float = Field(gt=0, le=100_000_000, description="Course cost in KES")
    completed_on: Day = Field(description="Date the course was completed, YYYY-MM-DD")
    leaving_on: Day = Field(description="Date of resignation, YYYY-MM-DD")

    @model_validator(mode="after")
    def _ordered(self) -> "RepaymentInput":
        if self.leaving_on < self.completed_on:
            raise ValueError("The resignation date must not be before the course was completed.")
        return self


class ToolResult(BaseModel):
    summary: str
    values: dict[str, Any]
    clauses: list[str]


def _dec(value: float | int) -> Decimal:
    return Decimal(str(value))


def _show(value: Decimal) -> str:
    value = value.quantize(Decimal("0.01"), ROUND_HALF_UP)
    return f"{int(value):,}" if value == value.to_integral() else f"{value:,.2f}".rstrip("0")


def completed_months(start: date, end: date) -> int:
    """Whole months worked from `start` through the end of `end`."""
    after = end + timedelta(days=1)
    return max(0, (after.year - start.year) * 12 + after.month - start.month
               - (after.day < start.day))  # fmt: skip


def easter(year: int) -> date:
    """Easter Sunday (anonymous Gregorian algorithm)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = divmod(b, 4)
    g = (8 * b + 13) // 25
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    m = (32 + 2 * e + 2 * i - h - k) % 7
    n = (a + 11 * h + 22 * m) // 451
    month, day = divmod(h + m - 7 * n + 114, 31)
    return date(year, month, day + 1)


def public_holidays(year: int, fixed: list[str]) -> set[date]:
    days = {datetime.strptime(f"{d} {year}", "%d %B %Y").date() for d in fixed}
    days |= {easter(year) - timedelta(days=2), easter(year) + timedelta(days=1)}
    for day in sorted(days):
        if day.weekday() == 6:
            while day in days:
                day += timedelta(days=1)
            days.add(day)
    return days


def annual_leave_balance(p: PolicySet, a: LeaveInput) -> ToolResult:
    rate, cap = p.facts["accrual_per_month"], p.facts["annual_leave_days"]
    counted_from = max(a.start_date, date(a.as_of.year, 1, 1))
    months = completed_months(counted_from, a.as_of)
    accrued = min(_dec(rate.value) * months, _dec(cap.value))
    clauses = [rate.clause, cap.clause]
    carried = _dec(a.days_carried_over)
    note = ""
    if carried:
        clauses.append("LV-2.3")
        if a.as_of > date(a.as_of.year, 3, 31):
            carried = Decimal(0)
            note = (
                " Carried-over days are left out because they lapse after 31 March. If you used "
                "them before then, leave them out of the days taken too."
            )
    balance = accrued + carried - _dec(a.days_taken)
    summary = (
        f"{_show(accrued)} days accrued over {months} completed months in {a.as_of.year}, "
        f"{_show(_dec(a.days_taken))} taken: a balance of {_show(balance)} working days.{note}"
    )
    values = {
        "completed_months": months,
        "accrued_days": float(accrued),
        "balance_days": float(balance),
    }
    return ToolResult(summary=summary, values=values, clauses=clauses)


def count_working_days(p: PolicySet, a: WorkingDaysInput) -> ToolResult:
    fact = p.facts["fixed_holidays"]
    holidays: set[date] = set()
    for year in range(a.first_day.year, a.last_day.year + 1):
        holidays |= public_holidays(year, fact.value)
    span = [a.first_day + timedelta(days=n) for n in range((a.last_day - a.first_day).days + 1)]
    weekdays = [d for d in span if d.weekday() < 5]
    skipped = [d for d in weekdays if d in holidays]
    count = len(weekdays) - len(skipped)
    listed = ", ".join(f"{d.day} {d:%B %Y}" for d in skipped)
    summary = f"{count} working days of annual leave needed."
    if skipped:
        summary += f" Public holidays not counted: {listed}."
    summary += " Idd and specially declared holidays are not included."
    values = {"working_days": count, "public_holidays": [d.isoformat() for d in skipped]}
    return ToolResult(summary=summary, values=values, clauses=[fact.clause])


def check_expense(p: PolicySet, a: ExpenseInput) -> ToolResult:
    fact = p.facts["meals_per_day" if a.category == "meals" else "hotel_per_night"]
    receipt = p.facts["receipt_above"]
    amount, limit = _dec(a.amount_kes), _dec(fact.value) * a.units
    payable = min(amount, limit)
    over = amount - payable
    summary = f"KES {_show(payable)} can be reimbursed, against a limit of KES {_show(limit)}."
    if over:
        summary += f" KES {_show(over)} is over the limit."
    summary += f" Attach a receipt for every expense above KES {_show(_dec(receipt.value))}."
    values = {
        "reimbursable_kes": float(payable),
        "limit_kes": float(limit),
        "over_limit_kes": float(over),
    }
    return ToolResult(summary=summary, values=values, clauses=[fact.clause, receipt.clause])


def mileage_claim(p: PolicySet, a: MileageInput) -> ToolResult:
    fact = p.facts["mileage_per_km"]
    total = _dec(a.kilometres) * _dec(fact.value)
    summary = f"KES {_show(total)} for {_show(_dec(a.kilometres))} km at KES {fact.value} a km."
    return ToolResult(summary=summary, values={"claim_kes": float(total)}, clauses=[fact.clause])


def training_repayment(p: PolicySet, a: RepaymentInput) -> ToolResult:
    threshold, period = p.facts["repayment_threshold"], p.facts["repayment_months"]
    months = completed_months(a.completed_on, a.leaving_on - timedelta(days=1))
    cost = _dec(a.course_cost_kes)
    if cost <= threshold.value:
        due, reason = Decimal(0), f"the course did not cost more than KES {threshold.value:,}"
    elif months >= period.value:
        due, reason = Decimal(0), f"{period.value} months have passed since the course"
    else:
        due = cost * (period.value - months) / period.value
        reason = f"{months} of {period.value} months completed since the course"
    summary = f"KES {_show(due)} to repay: {reason}."
    values = {"repay_kes": float(round(due, 2)), "completed_months": months}
    return ToolResult(summary=summary, values=values, clauses=[threshold.clause])


@dataclass(frozen=True)
class Tool:
    title: str
    description: str
    input_model: type[BaseModel]
    run: Callable[[PolicySet, Any], ToolResult]


TOOLS: dict[str, Tool] = {
    "annual_leave_balance": Tool(
        "Leave balance",
        "Work out annual leave accrued and remaining on a date.",
        LeaveInput,
        annual_leave_balance,
    ),
    "count_working_days": Tool(
        "Days off needed",
        "Count the annual leave days a period uses, skipping weekends and public holidays.",
        WorkingDaysInput,
        count_working_days,
    ),
    "check_expense": Tool(
        "Meal or hotel claim",
        "Work out how much of a meal or hotel bill in Kenya is paid back, and how much is over "
        "the limit, from the total and the number of days or nights.",
        ExpenseInput,
        check_expense,
    ),
    "mileage_claim": Tool(
        "Mileage claim",
        "Work out the claim for business travel in the employee's own car.",
        MileageInput,
        mileage_claim,
    ),
    "training_repayment": Tool(
        "Training repayment",
        "Work out how much of a course's cost is repaid when an employee resigns.",
        RepaymentInput,
        training_repayment,
    ),
}


def run_tool(policies: PolicySet, name: str, arguments: Any) -> ToolResult:
    """Validate and run a tool. Raises KeyError or pydantic.ValidationError."""
    tool = TOOLS[name]
    return tool.run(policies, tool.input_model.model_validate(arguments))
