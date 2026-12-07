"""REST API of Suite del Asesor.

Thin adapter: validates, calls `asesor_core` and returns. No business logic here.
User-facing text is returned in the language requested with `lang` (Spanish by default).
Run with: uv run uvicorn api.main:app --reload  (docs at /docs)
"""

from fastapi import APIRouter, FastAPI
from pydantic import BaseModel

from asesor_core import __version__
from asesor_core.common.i18n import DEFAULT_LANGUAGE, Language, translate

app = FastAPI(
    title="Suite del Asesor — API",
    version=__version__,
    description=(
        "MiFID II suitability, portfolio analysis and Spanish fund taxation engine. "
        f"{translate('disclaimer', Language.EN)}"
    ),
)

v1 = APIRouter(prefix="/v1")


class Health(BaseModel):
    status: str
    version: str
    disclaimer: str


@v1.get("/health", response_model=Health, tags=["system"], summary="API health")
def health(lang: Language = DEFAULT_LANGUAGE) -> Health:
    """Report that the API is up and which version is running."""
    return Health(status="ok", version=__version__, disclaimer=translate("disclaimer", lang))


app.include_router(v1)
