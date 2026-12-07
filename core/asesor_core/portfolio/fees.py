"""Cost of ongoing charges over time: the portfolio against a low-cost reference.

Both portfolios start with the same value and earn the same gross return; each year the
value is multiplied by (1 + gross return) x (1 - ongoing charges). The fee cost at a horizon
is the difference between the reference and the current portfolio: what the client stops
earning because of the higher charges, including the return those charges would have
earned. It is an illustration under fixed assumptions (`config/portfolio_v1.yaml`), not a
forecast: real returns vary and taxes and contributions are left out.
"""

from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from asesor_core.portfolio.data import HUNDRED
from asesor_core.portfolio.rules import FeeAssumptions


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class FeeProjectionYear(_Frozen):
    year: int = Field(ge=0)
    value_current: Decimal
    value_reference: Decimal

    @property
    def fee_cost(self) -> Decimal:
        """Euros lost to the higher charges by this year (negative if cheaper)."""
        return self.value_reference - self.value_current


class FeeProjection(_Frozen):
    initial_value: Decimal
    ter_pct: Decimal
    reference_ter_pct: Decimal
    gross_return_pct: Decimal
    years: tuple[FeeProjectionYear, ...] = Field(description="Year 0 to the last horizon")
    horizons_years: tuple[int, ...]

    def at(self, year: int) -> FeeProjectionYear:
        return self.years[year]

    @property
    def horizons(self) -> tuple[FeeProjectionYear, ...]:
        return tuple(self.at(year) for year in self.horizons_years)


def project_fee_cost(
    initial_value: Decimal, ter_pct: Decimal, assumptions: FeeAssumptions
) -> FeeProjection:
    """Yearly value of the portfolio with its own charges and with the reference charges."""
    growth = 1 + assumptions.gross_return_pct / HUNDRED
    factor_current = growth * (1 - ter_pct / HUNDRED)
    factor_reference = growth * (1 - assumptions.reference_ter_pct / HUNDRED)

    current = reference = initial_value
    years = [FeeProjectionYear(year=0, value_current=current, value_reference=reference)]
    for year in range(1, assumptions.horizons_years[-1] + 1):
        current *= factor_current
        reference *= factor_reference
        years.append(FeeProjectionYear(year=year, value_current=current, value_reference=reference))

    return FeeProjection(
        initial_value=initial_value,
        ter_pct=ter_pct,
        reference_ter_pct=assumptions.reference_ter_pct,
        gross_return_pct=assumptions.gross_return_pct,
        years=tuple(years),
        horizons_years=assumptions.horizons_years,
    )
