# PROGRESS.md

## Hecho
- Revisión y refinamiento del plan antes de empezar (PLAN.md, CLAUDE.md y PROGRESS.md reescritos).
- Sesión 0.1: repositorio git en `main`, `pyproject.toml` con uv (Python 3.12), paquete `asesor_core` con sus subpaquetes vacíos, app Streamlit de varias páginas con el aviso legal, API FastAPI con `GET /v1/salud`, tests (8), ruff, pyright y CI en GitHub Actions.

## Pendiente
- Sesión 0.2

## Decisiones
- **Un flujo integrado**: una sola app Streamlit de varias páginas (`app/`) que recorre un caso de cliente completo (idoneidad → cartera actual → plan de migración), en lugar de tres apps separadas. El perfil y la cartera pasan entre páginas a través de `st.session_state`; el JSON solo se usa para exportar e importar.
- **Lógica en el paquete desde el inicio**: `asesor_core` con los subpaquetes `comun`, `idoneidad`, `analizador` y `fiscal`. Sustituye a la decisión anterior de "extraer el núcleo al empezar la app 2".
- **API REST con FastAPI** (`api/`, módulo 4) como segundo adaptador fino sobre `asesor_core`, junto a la app Streamlit. Se descarta por ahora un frontend React: cuesta unas 8–10 sesiones más y aporta poco rigor normativo; queda como posible fase futura sobre la misma API.
- **Git**: repositorio privado `suite-asesor` en GitHub, con una sola rama `main` y push después de cada commit confirmado. Se valorará hacerlo público en la sesión F.1.
- El texto del aviso legal vive en un único sitio (`asesor_core.comun.aviso.AVISO_LEGAL`) y lo usan tanto la app como la API.
- Los tests de la API usan `httpx2`, el cliente que pide Starlette para su `TestClient` (con `httpx` salía un aviso de deprecación).
- **PDF con fpdf2** en lugar de WeasyPrint: sin dependencias nativas (GTK), funciona igual en Windows, en la CI y en Streamlit Cloud.
- **Audiencia mixta** (fintech, RegTech y banca privada): cada módulo debe lucir la ingeniería, la trazabilidad normativa y el valor para el asesor.
- El encaje se evalúa frente al **mercado objetivo** del producto (gobernanza de producto de MiFID II), no solo frente al SRI. Las preferencias de sostenibilidad siguen el Reglamento Delegado (UE) 2021/1253.
- Auditoría con **HMAC-SHA256** (no un hash sin clave), JSON canónico y un **ancla** con el hash de la última entrada, para detectar también el borrado de las últimas líneas.
- Parámetros fiscales en YAML **por ejercicio**; el simulador tiene en cuenta las otras rentas del ahorro del cliente.
