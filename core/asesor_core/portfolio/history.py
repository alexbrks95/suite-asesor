"""Monthly price histories: funds' net asset values, benchmark indices and the cash rate.

The histories are for statistics (returns, volatility, alpha, beta, tracking error and
correlation), so their values are floats; valuing a client's units in euros keeps using
the fund's `Decimal` net asset value. Every history has one value per month end, with no
gaps.

The demo histories are synthetic (`scripts/generate_nav_history.py`): the funds are
fictitious, so their past is too. They are stored as wide CSV files, one column per fund
(by ISIN) or per index (by name), with empty cells before a fund was launched.

A portfolio's history is a simulation with its **current weights**, rebalanced every
month. It is not the return the client has had: that would need the dates and amounts of
their purchases and sales (a money-weighted return).
"""

import calendar
import csv
import math
from collections.abc import Iterable, Mapping
from datetime import date
from decimal import Decimal
from io import StringIO
from itertools import pairwise
from pathlib import Path
from typing import TYPE_CHECKING, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

if TYPE_CHECKING:
    from asesor_core.portfolio.data import FundHistoryProvider

BASE_VALUE = 100.0


class HistoryError(ValueError):
    """A history file or series is invalid, or histories do not overlap."""


def month_end(year: int, month: int) -> date:
    return date(year, month, calendar.monthrange(year, month)[1])


def next_month_end(day: date) -> date:
    year, month = (day.year + 1, 1) if day.month == 12 else (day.year, day.month + 1)
    return month_end(year, month)


def is_month_end(day: date) -> bool:
    return day == month_end(day.year, day.month)


class PriceHistory(BaseModel):
    """Values at consecutive month ends, oldest first."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(min_length=1)
    dates: tuple[date, ...] = Field(min_length=2)
    values: tuple[float, ...]

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if len(self.dates) != len(self.values):
            raise ValueError(f"{self.name}: dates and values differ in length")
        if any(not math.isfinite(value) or value <= 0 for value in self.values):
            raise ValueError(f"{self.name}: values must be positive numbers")
        if not is_month_end(self.dates[0]):
            raise ValueError(f"{self.name}: dates must be month ends")
        for previous, current in pairwise(self.dates):
            if current != next_month_end(previous):
                raise ValueError(f"{self.name}: dates must be consecutive month ends")
        return self

    @property
    def start(self) -> date:
        return self.dates[0]

    @property
    def end(self) -> date:
        return self.dates[-1]

    def returns(self) -> tuple[float, ...]:
        """Simple monthly returns, one per month after the first date."""
        return tuple(b / a - 1 for a, b in pairwise(self.values))

    def since(self, start: date) -> "PriceHistory":
        """The history from `start` (a date it contains) to the end."""
        try:
            index = self.dates.index(start)
        except ValueError:
            raise HistoryError(f"{self.name} has no value at {start}") from None
        return self.model_copy(update={"dates": self.dates[index:], "values": self.values[index:]})


def read_histories(path: Path) -> dict[str, PriceHistory]:
    """Every column of a wide CSV file (first column `date`) as a history.

    A column may start empty (a fund launched later) but has no gaps after its first value.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError as error:
        raise HistoryError(f"Cannot read histories from {path}") from error
    rows = list(csv.reader(StringIO(text)))
    if not rows or rows[0][:1] != ["date"] or len(rows[0]) < 2:
        raise HistoryError(f"{path} must start with a 'date' column and one series or more")
    names = rows[0][1:]
    columns: dict[str, tuple[list[date], list[float]]] = {name: ([], []) for name in names}
    try:
        for row in rows[1:]:
            day = date.fromisoformat(row[0])
            for name, cell in zip(names, row[1:], strict=True):
                dates, values = columns[name]
                if cell:
                    dates.append(day)
                    values.append(float(cell))
                elif dates:
                    raise HistoryError(f"{path}: {name} has a gap at {day}")
        return {
            name: PriceHistory(name=name, dates=tuple(dates), values=tuple(values))
            for name, (dates, values) in columns.items()
        }
    except ValueError as error:  # also pydantic's ValidationError
        raise HistoryError(f"Invalid history in {path}: {error}") from error


def write_histories(histories: Iterable[PriceHistory]) -> str:
    """Histories as a wide CSV text with four decimal places (the inverse of reading)."""
    histories = list(histories)
    days = sorted({day for history in histories for day in history.dates})
    by_name = [dict(zip(h.dates, h.values, strict=True)) for h in histories]
    lines = [",".join(["date", *(h.name for h in histories)])]
    for day in days:
        cells = [f"{values[day]:.4f}" if day in values else "" for values in by_name]
        lines.append(",".join([day.isoformat(), *cells]))
    return "\n".join(lines) + "\n"


# --- Portfolio histories --------------------------------------------------------------------


def rebalanced_history(
    name: str, weights: Mapping[str, Decimal], histories: Mapping[str, PriceHistory]
) -> PriceHistory:
    """Base-100 history of a mix rebalanced to `weights` every month.

    Uses the months all the histories share: it starts when the youngest one starts.
    """
    if not weights:
        raise HistoryError("No weights to combine")
    parts = [histories[key] for key in weights]
    start, end = max(h.start for h in parts), min(h.end for h in parts)
    if start >= end:
        raise HistoryError(f"The histories of {name} do not overlap")
    total = float(sum(weights.values(), Decimal(0)))
    shares = [float(weight) / total for weight in weights.values()]
    returns = [history.since(start).returns()[: _months(start, end)] for history in parts]
    dates, values = [start], [BASE_VALUE]
    for month, day in enumerate(_month_ends(start, end)[1:]):
        mix = sum(share * r[month] for share, r in zip(shares, returns, strict=True))
        dates.append(day)
        values.append(values[-1] * (1 + mix))
    return PriceHistory(name=name, dates=tuple(dates), values=tuple(values))


def portfolio_history(
    weights: Mapping[str, Decimal], provider: "FundHistoryProvider"
) -> PriceHistory:
    """The portfolio's funds with their current weights, rebalanced monthly (base 100)."""
    histories = {isin: provider.get_nav_history(isin) for isin in weights}
    return rebalanced_history("portfolio", weights, histories)


def composite_benchmark_history(
    weights: Mapping[str, Decimal], provider: "FundHistoryProvider"
) -> PriceHistory:
    """Each fund's benchmark with the fund's current weight, rebalanced monthly (base 100).

    Funds that share a benchmark add their weights. The composite starts when the
    portfolio's history starts, so the two always cover the same months.
    """
    by_benchmark: dict[str, Decimal] = {}
    for isin, weight in weights.items():
        benchmark = provider.get_fund(isin).benchmark
        by_benchmark[benchmark] = by_benchmark.get(benchmark, Decimal(0)) + weight
    histories = {name: provider.get_benchmark_history(name) for name in by_benchmark}
    start = portfolio_history(weights, provider).start
    histories = {name: history.since(start) for name, history in histories.items()}
    return rebalanced_history("benchmark", by_benchmark, histories)


def _month_ends(start: date, end: date) -> list[date]:
    days = [start]
    while days[-1] < end:
        days.append(next_month_end(days[-1]))
    return days


def _months(start: date, end: date) -> int:
    return (end.year - start.year) * 12 + end.month - start.month
