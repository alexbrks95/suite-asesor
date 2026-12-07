"""User-facing explanation of a portfolio analysis, shared by the app and the PDF.

These functions only turn results into translated text: labels from the catalogues,
amounts and percentages formatted for the language, and rule messages. They take no
decisions; the logic stays in `analysis.py`, `fit.py` and `alerts.py`.
"""

from collections.abc import Iterable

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
from asesor_core.portfolio.fit import PortfolioFit, PortfolioFitOutcome
from asesor_core.portfolio.model import Portfolio
from asesor_core.portfolio.rules import PortfolioRules, RuleResult, portfolio_message
from asesor_core.suitability.presentation import outcome_text

Row = tuple[str, ...]


def fund_name(isin: str, provider: FundDataProvider, lang: Language) -> str:
    return provider.get_fund(isin).name.get(lang)


def portfolio_outcome_text(outcome: PortfolioFitOutcome, lang: Language) -> str:
    return translate(f"portfolio.fit.outcome.{outcome.value}", lang)


def indicative_risk_text(analysis: PortfolioAnalysis, lang: Language) -> str:
    """For example "Clase 4"."""
    return translate("portfolio.page.risk_class", lang, risk_class=analysis.risk.risk_class)


def risk_basis_text(analysis: PortfolioAnalysis, lang: Language) -> str:
    """What the risk class is based on, e.g. "... volatilidad anualizada del 14,3 % en 60 meses"."""
    risk = analysis.risk
    params: dict[str, object] = {"min_months": risk.min_months}
    if risk.volatility_pct is not None:
        params |= {
            "volatility_pct": format_percent(risk.volatility_pct, lang),
            "months": risk.months,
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


def overlap_rows(
    analysis: PortfolioAnalysis, provider: FundDataProvider, lang: Language
) -> list[Row]:
    """(fund A, fund B, overlap, shared holdings) for each pair, highest overlap first."""
    return [
        (
            fund_name(overlap.isin_a, provider, lang),
            fund_name(overlap.isin_b, provider, lang),
            format_percent(overlap.overlap_pct, lang),
            str(len(overlap.common_holdings)),
        )
        for overlap in analysis.overlaps
    ]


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
