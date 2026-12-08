"""Configuration and example data, loaded once per server process."""

import streamlit as st

from asesor_core.common.clients import ExampleClient, load_clients
from asesor_core.portfolio.data import LocalFundDataProvider
from asesor_core.portfolio.rules import PortfolioRules, load_portfolio_rules
from asesor_core.suitability.fit import FitRules, load_fit_rules
from asesor_core.suitability.products import Product, load_products
from asesor_core.suitability.questionnaire import Questionnaire, load_questionnaire
from asesor_core.tax.savings_tax import TaxRules, load_tax_rules


@st.cache_resource
def questionnaire() -> Questionnaire:
    return load_questionnaire()


@st.cache_resource
def clients() -> tuple[ExampleClient, ...]:
    return load_clients()


@st.cache_resource
def products() -> tuple[Product, ...]:
    return load_products()


@st.cache_resource
def fit_rules() -> FitRules:
    return load_fit_rules()


@st.cache_resource
def fund_provider() -> LocalFundDataProvider:
    return LocalFundDataProvider()


@st.cache_resource
def portfolio_rules() -> PortfolioRules:
    return load_portfolio_rules()


@st.cache_resource
def tax_rules() -> TaxRules:
    return load_tax_rules()


def example_client(client_id: object) -> ExampleClient | None:
    """The example client with this pseudonym (UUID or its string), if any."""
    return next((client for client in clients() if str(client.id) == str(client_id)), None)
