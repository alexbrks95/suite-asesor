"""User-facing explanation of a portfolio analysis, shared by the app and the PDF.

These functions only turn results into translated text: labels from the catalogues,
amounts and percentages formatted for the language, and rule messages. They take no
decisions; the logic stays in `analysis.py`, `fit.py` and `alerts.py`.
"""

from collections.abc import Iterable
from decimal import Decimal

from asesor_core.common.i18n import (
    Language,
    format_amount,
    format_date,
    format_number,
    format_percent,
    format_years,
    translate,
)
from asesor_core.portfolio.analysis import PortfolioAnalysis
from asesor_core.portfolio.data import FundDataProvider
from asesor_core.portfolio.fees import CostVerdict
from asesor_core.portfolio.fit import PortfolioFit, PortfolioFitOutcome
from asesor_core.portfolio.model import Portfolio
from asesor_core.portfolio.performance import Period, SeriesPerformance
from asesor_core.portfolio.rules import PortfolioRules, RuleResult, portfolio_message
from asesor_core.suitability.presentation import outcome_text

Row = tuple[str, ...]

RETURN_PERIODS = (Period.YTD, Period.Y1, Period.Y3, Period.Y5, Period.Y10)
RISK_COLUMNS = (
    "volatility",
    "max_drawdown",
    "sharpe",
    "alpha",
    "beta",
    "tracking_error",
    "information_ratio",
)
_FRACTIONS = frozenset({"volatility", "max_drawdown", "alpha", "tracking_error"})


def fund_name(isin: str, provider: FundDataProvider, lang: Language) -> str:
    return provider.get_fund(isin).name.get(lang)


def portfolio_outcome_text(outcome: PortfolioFitOutcome, lang: Language) -> str:
    return translate(f"portfolio.fit.outcome.{outcome.value}", lang)


def indicative_risk_text(analysis: PortfolioAnalysis, lang: Language) -> str:
    """For example "Clase 4"."""
    return translate("portfolio.page.risk_class", lang, risk_class=analysis.risk.risk_class)


def risk_basis_text(analysis: PortfolioAnalysis, lang: Language) -> str:
    """What the risk class is based on, e.g. "... volatilidad equivalente al VaR del 14,3 % ..."."""
    risk = analysis.risk
    params: dict[str, object] = {"min_months": risk.min_months}
    if risk.vev_pct is not None and risk.holding_years is not None:
        params |= {
            "vev_pct": format_percent(risk.vev_pct, lang),
            "months": risk.months,
            "holding_years": format_number(risk.holding_years, lang, decimals=1),
        }
    basis = translate(f"portfolio.risk_basis.{risk.basis.value}", lang, **params)
    return translate("portfolio.page.risk_summary", lang, risk_class=risk.risk_class, basis=basis)


def position_rows(
    analysis: PortfolioAnalysis, provider: FundDataProvider, lang: Language
) -> list[Row]:
    """(fund, ISIN, value, weight, TER, SRI) for each position, largest first."""
    rows = []
    for isin, weight in sorted(analysis.weights.items(), key=lambda item: item[1], reverse=True):
        fund = provider.get_fund(isin)
        rows.append(
            (
                fund.name.get(lang),
                isin,
                format_amount(analysis.values[isin], lang),
                format_percent(weight, lang),
                format_percent(fund.ter_pct, lang, decimals=2),
                str(fund.sri),
            )
        )
    return rows


def lot_rows(portfolio: Portfolio, provider: FundDataProvider, lang: Language) -> list[Row]:
    """(fund, purchase date, units, price per unit) for each tax lot."""
    return [
        (
            fund_name(isin, provider, lang),
            format_date(lot.purchase_date, lang),
            format_number(lot.units, lang, decimals=4).rstrip("0").rstrip(".,"),
            format_amount(lot.unit_price, lang),
        )
        for isin, lot in portfolio.lot_rows()
    ]


def region_rows(analysis: PortfolioAnalysis, lang: Language) -> list[tuple[str, str]]:
    return [
        (translate(f"portfolio.region.{region.value}", lang), format_percent(share, lang))
        for region, share in analysis.regions.items()
    ]


def sector_rows(analysis: PortfolioAnalysis, lang: Language) -> list[tuple[str, str]]:
    return [
        (translate(f"portfolio.sector.{sector.value}", lang), format_percent(share, lang))
        for sector, share in analysis.sectors.items()
    ]


def not_available(lang: Language) -> str:
    return translate("portfolio.page.not_available", lang)


def fraction_text(
    value: float | None, lang: Language, decimals: int = 1, signed: bool = False
) -> str:
    """A statistic in fractions (0.05) as a percentage ("5,0 %"); "N/D" when missing."""
    if value is None:
        return not_available(lang)
    text = format_percent(Decimal(str(value)) * 100, lang, decimals)
    return f"+{text}" if signed and value > 0 and not text.startswith("-") else text


def ratio_text(value: float | None, lang: Language) -> str:
    return not_available(lang) if value is None else format_number(Decimal(str(value)), lang, 2)


def _by_weight(analysis: PortfolioAnalysis) -> list[str]:
    return sorted(analysis.weights, key=lambda isin: analysis.weights[isin], reverse=True)


def _series(
    analysis: PortfolioAnalysis, provider: FundDataProvider, lang: Language
) -> list[tuple[str, SeriesPerformance]]:
    """Each fund (largest first), then the portfolio and its composite benchmark."""
    performance = analysis.performance
    return [
        *(
            (fund_name(isin, provider, lang), performance.funds[isin])
            for isin in _by_weight(analysis)
        ),
        (translate("portfolio.page.portfolio_row", lang), performance.portfolio),
        (translate("portfolio.page.composite_row", lang), performance.composite_benchmark),
    ]


def return_rows(
    analysis: PortfolioAnalysis, provider: FundDataProvider, lang: Language
) -> list[Row]:
    """(name, year to date, 1, 3, 5 and 10 years): cumulative this year, annualised otherwise."""
    rows = []
    for name, series in _series(analysis, provider, lang):
        cells = []
        for period in RETURN_PERIODS:
            item = series.period(period)
            cells.append(
                fraction_text(item.cumulative if period is Period.YTD else item.annualised, lang)
            )
        rows.append((name, *cells))
    return rows


def risk_rows(
    analysis: PortfolioAnalysis, provider: FundDataProvider, lang: Language, months: int
) -> list[Row]:
    """(name, volatility, maximum drawdown, Sharpe, alpha, beta, tracking error, information
    ratio) over the last `months` months; the composite benchmark has no figures against an
    index."""
    rows = []
    for name, series in _series(analysis, provider, lang):
        stats = series.risk[months]
        cells = [
            fraction_text(getattr(stats, key), lang)
            if key in _FRACTIONS
            else ratio_text(getattr(stats, key), lang)
            for key in RISK_COLUMNS
        ]
        rows.append((name, *cells))
    return rows


def correlation_rows(
    analysis: PortfolioAnalysis, provider: FundDataProvider, lang: Language
) -> list[Row]:
    """(fund A, fund B, correlation) for each pair, the most correlated first."""
    return [
        (
            fund_name(isin_a, provider, lang),
            fund_name(isin_b, provider, lang),
            ratio_text(correlation, lang),
        )
        for isin_a, isin_b, correlation in analysis.performance.correlations.pairs()
    ]


def correlation_help(analysis: PortfolioAnalysis, lang: Language) -> str:
    return translate(
        "portfolio.page.correlation_help", lang, months=analysis.performance.correlations.months
    )


def diversification_text(analysis: PortfolioAnalysis, lang: Language) -> str:
    result = analysis.performance.diversification
    if result is None:
        return translate("portfolio.page.diversification_none", lang)
    return translate(
        "portfolio.page.diversification",
        lang,
        weighted=fraction_text(result.weighted_volatility, lang),
        portfolio=fraction_text(result.portfolio_volatility, lang),
        reduction=fraction_text(result.risk_reduction, lang, decimals=0),
    )


def performance_help(analysis: PortfolioAnalysis, lang: Language) -> str:
    return translate(
        "portfolio.page.performance_help",
        lang,
        date=format_date(analysis.performance.portfolio.end, lang),
    )


def repeated_holding_rows(
    analysis: PortfolioAnalysis, provider: FundDataProvider, lang: Language
) -> list[Row]:
    """(holding, funds that hold it, its weight in the portfolio), the largest first."""
    return [
        (
            holding.name,
            ", ".join(fund_name(isin, provider, lang) for isin in holding.isins),
            format_percent(holding.portfolio_pct, lang),
        )
        for holding in analysis.repeated_holdings
    ]


def cost_rows(analysis: PortfolioAnalysis, provider: FundDataProvider, lang: Language) -> list[Row]:
    """(fund, category, TER, typical TER, net alpha, period, against the index over 3 and 5
    years, information ratio, whether the results cover the charges), largest fund first."""
    rows = []
    for cost in analysis.costs:
        verdict = translate(f"portfolio.cost_verdict.{cost.verdict.value}", lang)
        rows.append(
            (
                fund_name(cost.isin, provider, lang),
                translate(f"portfolio.category.{cost.category.value}", lang),
                format_percent(cost.ter_pct, lang, decimals=2),
                format_percent(cost.reference_ter_pct, lang, decimals=2),
                fraction_text(cost.net_alpha, lang, decimals=2, signed=True),
                format_years(cost.months // 12, lang) if cost.months else not_available(lang),
                fraction_text(cost.excess_return[Period.Y3], lang, decimals=2, signed=True),
                fraction_text(cost.excess_return[Period.Y5], lang, decimals=2, signed=True),
                ratio_text(cost.information_ratio, lang),
                verdict,
            )
        )
    return rows


def cost_summary(analysis: PortfolioAnalysis, lang: Language) -> str:
    """How many funds have covered their charges, and how many charge more than typical
    without doing so."""
    covered = sum(cost.verdict is CostVerdict.COVERED for cost in analysis.costs)
    unjustified = sum(cost.unjustified for cost in analysis.costs)
    return translate(
        "portfolio.page.costs_summary",
        lang,
        covered=covered,
        funds=len(analysis.costs),
        unjustified=unjustified,
    )


def fee_rows(analysis: PortfolioAnalysis, lang: Language) -> list[Row]:
    """(horizon, value with current charges, value with typical charges, difference, charges
    paid)."""
    return [
        (
            format_years(year.year, lang),
            format_amount(year.value_with_costs, lang),
            format_amount(year.value_reference, lang),
            format_amount(year.cost_vs_reference, lang),
            format_amount(year.fee_cost, lang),
        )
        for year in analysis.fees.horizons
    ]


def fees_help(analysis: PortfolioAnalysis, lang: Language) -> str:
    return translate(
        "portfolio.page.fees_help",
        lang,
        ter=format_percent(analysis.fees.ter_pct, lang, decimals=2),
        reference=format_percent(analysis.fees.reference_ter_pct, lang, decimals=2),
        gross=format_percent(analysis.fees.gross_return_pct, lang),
    )


def fund_fit_rows(fit: PortfolioFit, provider: FundDataProvider, lang: Language) -> list[Row]:
    """(fund, weight, outcome, rules not met, justifiable for diversification)."""
    return [
        (
            fund_name(fund.isin, provider, lang),
            format_percent(fund.weight_pct, lang),
            outcome_text(fund.fit.outcome, lang, short=True),
            ", ".join(check.rule_id.value for check in fund.fit.failed_checks) or "—",
            translate("portfolio.page.answer_yes", lang) if fund.justifiable else "—",
        )
        for fund in fit.funds
    ]


def fit_shares_text(fit: PortfolioFit, lang: Language) -> str:
    return translate(
        "portfolio.page.fit_shares",
        lang,
        outside=format_percent(fit.outside_target_market_pct, lang),
        unmet=format_percent(fit.preferences_unmet_pct, lang),
    )


def rule_items(
    results: Iterable[RuleResult],
    rules: PortfolioRules,
    provider: FundDataProvider,
    lang: Language,
) -> list[tuple[str, str]]:
    """(rule id, message) for each check or alert."""
    return [
        (result.rule_id.value, portfolio_message(result, rules, provider, lang))
        for result in results
    ]
