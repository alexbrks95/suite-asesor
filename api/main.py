"""REST API of Suite del Asesor.

Thin adapter: validates, calls `asesor_core` and returns. No business logic here.
User-facing text is returned in the language requested with `lang` (Spanish by default),
errors as problem details (RFC 9457) and amounts in euros as decimal strings.
Run with: uv run uvicorn api.main:app --reload  (docs at /docs)
"""

from dotenv import load_dotenv
from fastapi import APIRouter, FastAPI
from pydantic import BaseModel

from api.problems import install_problem_handlers
from api.routes import audit, funds, portfolio, reports, suitability, tax
from asesor_core import __version__
from asesor_core.common.i18n import DEFAULT_LANGUAGE, Language, translate
from asesor_core.common.paths import PROJECT_ROOT

# The audit key (AUDIT_HMAC_KEY) comes from .env locally, from the secrets when deployed.
load_dotenv(PROJECT_ROOT / ".env")

app = FastAPI(
    title="Suite del Asesor — API",
    version=__version__,
    description=(
        "MiFID II suitability, portfolio analysis and Spanish fund taxation engine. "
        f"{translate('disclaimer', Language.EN)}"
    ),
    openapi_tags=[
        {"name": "suitability", "description": "Questionnaire, risk profile and product fit"},
        {"name": "audit", "description": "Tamper-evident log of suitability assessments"},
        {"name": "portfolio", "description": "Analysis of a portfolio and its fit"},
        {"name": "tax", "description": "Savings income tax, fund switches and migration"},
        {"name": "funds", "description": "The example funds and their switch regime"},
        {"name": "reports", "description": "PDF reports of each step of a client case"},
        {"name": "system", "description": "Health of the API"},
    ],
)
install_problem_handlers(app)

v1 = APIRouter(prefix="/v1")


class Health(BaseModel):
    status: str
    version: str
    disclaimer: str


@v1.get("/health", response_model=Health, tags=["system"], summary="API health")
def health(lang: Language = DEFAULT_LANGUAGE) -> Health:
    """Report that the API is up and which version is running."""
    return Health(status="ok", version=__version__, disclaimer=translate("disclaimer", lang))


v1.include_router(suitability.router)
v1.include_router(audit.router)
v1.include_router(portfolio.router)
v1.include_router(tax.router)
v1.include_router(funds.router)
v1.include_router(reports.router)
app.include_router(v1)
