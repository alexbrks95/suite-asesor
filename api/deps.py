"""Configuration, example data and audit settings the routes depend on.

Everything is loaded once per process. Tests replace the audit settings with
`app.dependency_overrides[audit_settings]` so they never touch the real log.
"""

from dataclasses import dataclass
from functools import cache
from pathlib import Path

from asesor_core.portfolio.data import LocalFundDataProvider
from asesor_core.portfolio.rules import PortfolioRules, load_portfolio_rules
from asesor_core.suitability.audit import AUDIT_ANCHOR_PATH, AUDIT_LOG_PATH
from asesor_core.suitability.fit import FitRules, load_fit_rules
from asesor_core.suitability.products import Product, load_products
from asesor_core.suitability.questionnaire import Questionnaire, load_questionnaire
from asesor_core.tax.savings_tax import TaxRules, load_tax_rules


@cache
def questionnaire() -> Questionnaire:
    return load_questionnaire()


@cache
def fit_rules() -> FitRules:
    return load_fit_rules()


@cache
def products() -> tuple[Product, ...]:
    return load_products()


@cache
def fund_provider() -> LocalFundDataProvider:
    return LocalFundDataProvider()


@cache
def portfolio_rules() -> PortfolioRules:
    return load_portfolio_rules()


@cache
def tax_rules() -> TaxRules:
    return load_tax_rules()


@dataclass(frozen=True)
class AuditSettings:
    log_path: Path
    anchor_path: Path


def audit_settings() -> AuditSettings:
    """Where the audit log and its anchor live (the key comes from `AUDIT_HMAC_KEY`)."""
    return AuditSettings(log_path=AUDIT_LOG_PATH, anchor_path=AUDIT_ANCHOR_PATH)
