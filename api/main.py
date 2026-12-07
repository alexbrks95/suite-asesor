"""API REST de la Suite del Asesor.

Adaptador fino: valida, llama a `asesor_core` y devuelve. Sin lógica de negocio.
Ejecutar con: uv run uvicorn api.main:app --reload  (documentación en /docs)
"""

from fastapi import APIRouter, FastAPI
from pydantic import BaseModel

from asesor_core import __version__
from asesor_core.comun.aviso import AVISO_LEGAL

app = FastAPI(
    title="Suite del Asesor — API",
    version=__version__,
    description=(
        "Motor de idoneidad MiFID II, análisis de cartera y fiscalidad de fondos en España. "
        f"{AVISO_LEGAL}"
    ),
)

v1 = APIRouter(prefix="/v1")


class Salud(BaseModel):
    estado: str
    version: str
    aviso: str


@v1.get("/salud", response_model=Salud, tags=["sistema"], summary="Estado de la API")
def salud() -> Salud:
    """Indica que la API está en marcha y qué versión se está ejecutando."""
    return Salud(estado="ok", version=__version__, aviso=AVISO_LEGAL)


app.include_router(v1)
