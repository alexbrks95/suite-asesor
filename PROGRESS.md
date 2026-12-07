# PROGRESS.md

## Hecho
- Revisión y refinamiento del plan antes de empezar (PLAN.md, CLAUDE.md y PROGRESS.md reescritos).
- Sesión 0.1: repositorio git en `main`, `pyproject.toml` con uv (Python 3.12), paquete `asesor_core` con sus subpaquetes vacíos, app Streamlit de varias páginas con el aviso legal, API FastAPI con un endpoint de salud, tests, ruff, pyright y CI en GitHub Actions.
- Sesión 0.2:
  - Cambio de convención de idiomas: código, comentarios, tests y documentación del repo en inglés; lo que se ve en el navegador, bilingüe. Se renombró lo hecho en la 0.1 (`common`, `suitability`, `portfolio`, `tax`; `app/main.py` + `app/views/`; `GET /v1/health`).
  - i18n (`common/i18n.py` + `locales/es.yaml`, `en.yaml`), selector de idioma en la app, parámetro `lang` en la API.
  - Validador y generador de ISIN ficticios (`common/isin.py`), carga de YAML versionados (`common/config.py`), 3 clientes ficticios con textos en es/en (`data/examples/clients.yaml`, `common/clients.py`).
  - ADR 0000 (plantilla), 0001 (flujo integrado) y 0002 (interfaz bilingüe); esqueleto de `docs/regulatory_matrix.md`. 73 tests.

## Pendiente
- Sesión 1.1
- TODO-VERIFY: que el prefijo ficticio `ZZ` no lo use ninguna agencia de codificación (ANNA) para emitir ISIN.
- TODO-VERIFY: referencias exactas de las directrices de ESMA en `docs/regulatory_matrix.md`.
- Formato de números e importes según el idioma (1.234,56 € / €1,234.56): hacerlo cuando aparezcan los primeros importes en la interfaz (sesión 1.4 o 2.3).

## Decisiones
- **Un flujo integrado**: una sola app Streamlit de varias páginas (`app/`) que recorre un caso de cliente completo (idoneidad → cartera actual → plan de migración), en lugar de tres apps separadas. El perfil y la cartera pasan entre páginas a través de `st.session_state`; el JSON solo se usa para exportar e importar.
- **Lógica en el paquete desde el inicio**: `asesor_core` con los subpaquetes `common`, `suitability`, `portfolio` y `tax`. Sustituye a la decisión anterior de "extraer el núcleo al empezar la app 2".
- **API REST con FastAPI** (`api/`, módulo 4) como segundo adaptador fino sobre `asesor_core`, junto a la app Streamlit. Se descarta por ahora un frontend React: cuesta unas 8–10 sesiones más y aporta poco rigor normativo; queda como posible fase futura sobre la misma API.
- **Git**: repositorio privado `suite-asesor` en GitHub, con una sola rama `main` y push después de cada commit confirmado. Se valorará hacerlo público en la sesión F.1.
- **Idiomas** (ADR 0002): código, comentarios, tests, documentación del repo y commits en inglés; interfaz en español (por defecto) e inglés. Los textos visibles salen de catálogos YAML con un test de paridad de claves y parámetros; la lógica devuelve claves de mensaje, no frases. En los datos, claves en inglés y textos `{es, en}`. `PLAN.md`, `CLAUDE.md` y `PROGRESS.md` siguen en español. Se descartó gettext/Babel por desproporcionado para dos idiomas.
- El idioma elegido vive en `st.session_state` y solo se accede a él desde `app/state.py` (`t(key, **params)`). Streamlit ejecuta `app/main.py` con `app/` en el path, así que las páginas importan `state` como módulo de primer nivel.
- Los tests de la API usan `httpx2`, el cliente que pide Starlette para su `TestClient` (con `httpx` salía un aviso de deprecación).
- ISIN ficticios con el prefijo `ZZ` (reservado en ISO 3166-1 para uso privado). El validador comprueba formato y dígito de control, no que el país exista, para aceptar los ficticios.
- Los YAML de `config/` llevan `version`, `validity` (`valid_from`/`valid_to`), `source` (una o varias) y `last_reviewed`; el resto de claves es contenido que valida cada módulo.
- Los clientes de ejemplo prohíben campos no previstos (`extra="forbid"`), para que no se cuelen datos personales. Sus respuestas al cuestionario y su cartera se añaden en las sesiones 1.1 y 2.1.
- **PDF con fpdf2** en lugar de WeasyPrint: sin dependencias nativas (GTK), funciona igual en Windows, en la CI y en Streamlit Cloud.
- **Audiencia mixta** (fintech, RegTech y banca privada): cada módulo debe lucir la ingeniería, la trazabilidad normativa y el valor para el asesor.
- El encaje se evalúa frente al **mercado objetivo** del producto (gobernanza de producto de MiFID II), no solo frente al SRI. Las preferencias de sostenibilidad siguen el Reglamento Delegado (UE) 2021/1253.
- Auditoría con **HMAC-SHA256** (no un hash sin clave), JSON canónico y un **ancla** con el hash de la última entrada, para detectar también el borrado de las últimas líneas.
- Parámetros fiscales en YAML **por ejercicio**; el simulador tiene en cuenta las otras rentas del ahorro del cliente.
