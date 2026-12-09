# CLAUDE.md — Reglas de trabajo para este repositorio

Este repositorio es un **portfolio profesional**: una aplicación para asesores e inversores en España (MiFID II, fiscalidad de fondos, análisis de carteras). Lo va a leer gente de entidades financieras reguladas: la calidad, la claridad y el rigor normativo importan tanto como el código.

El plan completo está en `PLAN.md`. Léelo antes de empezar cualquier sesión.

## Regla principal: trabajar por sesiones con paradas

- Ejecuta **solo la sesión que te indique** (p. ej. "Haz la sesión 1.2"). Nunca empieces la siguiente por iniciativa propia.
- Dentro de una sesión, cuando llegues a un bloque marcado **⏸ PARADA**, detente por completo y:
  1. Resume en 5–10 líneas qué has hecho y qué decisiones has tomado.
  2. Ejecuta los tests, el linter y pyright, y muestra el resultado.
  3. Di exactamente qué debo probar yo a mano (comando y qué debería ver).
  4. Propón el mensaje de commit (Conventional Commits, **en inglés**).
  5. **Espera** a que yo responda "ok", "commit" o con correcciones. No hagas el commit sin mi confirmación.
- **Git**: repositorio privado `suite-asesor` en GitHub, con una sola rama `main`. Cuando yo confirme un commit, haces el commit **y el push** a `origin main`, y compruebas que la CI pasa (`gh run list`). Nunca `push --force`, nunca cambies la visibilidad del repo sin que te lo pida.
- Si una tarea resulta mucho más grande de lo previsto, o hay una decisión de diseño con varias opciones razonables, **para y pregunta** antes de seguir.
- Si al final de una sesión queda trabajo pendiente, apúntalo en `PROGRESS.md` (sección "Pendiente").

## Idiomas

- **Código, comentarios, docstrings, tests, mensajes de excepción y logs: en inglés.** Nombres de código en inglés también para los conceptos de negocio (`risk_profile`, `fund_transfer`, `suitability`).
- **Lo que ve el usuario en el navegador es bilingüe (español e inglés)**, con un selector de idioma en la app; el español es el idioma por defecto. Esto incluye los textos de la interfaz, los motivos de los rechazos, las alertas, los informes PDF y el contenido visible de los datos de ejemplo.
  - Ningún texto visible se escribe en el código: se toma de los catálogos de traducción (`core/asesor_core/common/locales/{es,en}.yaml`) mediante `translate(key, lang, **params)`. Un test comprueba que los dos catálogos tienen las mismas claves y los mismos parámetros.
  - La lógica de negocio devuelve **claves de mensaje y parámetros** (p. ej. el id de una regla), nunca frases ya redactadas; la traducción se hace al presentar.
  - En YAML, las **claves van en inglés** y los textos visibles se escriben como `{es: ..., en: ...}`.
  - La API acepta `lang` (`es` por defecto) y devuelve los textos visibles en ese idioma.
- **Documentación del repo** (`README.md`, `docs/`, ADR): en inglés. Excepción: `README.es.md`, traducción completa del README para quien llegue desde España; cualquier cambio en `README.md` se refleja también en él. Las citas normativas conservan su nombre oficial (p. ej. "Ley 35/2006, art. 94").
- **Commits**: Conventional Commits en inglés: `feat(suitability): ...`, `test(core): ...`, `docs: ...`.
- `PLAN.md`, `CLAUDE.md` y `PROGRESS.md` son documentos de trabajo y siguen en español. Los nombres de funciones que aparecen en el plan son descriptivos: impleméntalos con su equivalente en inglés (ver la tabla de nombres de `PLAN.md`).

## Stack y convenciones

- Python 3.12, gestionado con `uv`. Un único `pyproject.toml` en la raíz.
- Toda la lógica de negocio vive en el paquete `asesor_core` (en `core/`, instalado en modo editable) desde el primer día, repartida en subpaquetes: `common`, `suitability`, `portfolio` y `tax`.
- **Una sola app Streamlit de varias páginas** en `app/` (`app/main.py` + `app/views/`). El estado compartido entre páginas (idioma, cliente, perfil y cartera) solo se toca a través de `app/state.py`.
- **API REST con FastAPI** en `api/`, versionada bajo `/v1`. Es un adaptador fino igual que la app: valida, llama a `asesor_core` y devuelve. Errores en formato *problem details* (RFC 9457) e importes en euros serializados como cadena decimal, nunca como float. Los cambios en `openapi.json` deben ser intencionados (hay un test de contrato).
- Gráficos con **Plotly**. PDF con **fpdf2** (Python puro, sin dependencias nativas), con una plantilla base en `asesor_core/common/pdf.py` y una fuente TTF incluida en el repo para que se vean bien €, ñ y las tildes.
- Validación de datos con **Pydantic v2**. Cálculos con `decimal.Decimal` cuando sean importes en euros; `float`/numpy solo para simulaciones y gráficos. **Redondeo solo al presentar** (`quantize(Decimal("0.01"), ROUND_HALF_UP)`), nunca en pasos intermedios. El formato de números e importes depende del idioma (1.234,56 € frente a €1,234.56).
- Tests con **pytest** en `tests/` (unitarios de la lógica y de la API con el `TestClient` de FastAPI; nunca de la interfaz de Streamlit). **hypothesis** para las propiedades invariantes (p. ej. el perfil nunca supera la capacidad; FIFO conserva las participaciones). Cobertura con **pytest-cov**.
- Linter y formato con **ruff**; tipos con **pyright** (modo básico).
- La **lógica de negocio nunca va en `app/` ni en `api/`**: las páginas y las rutas solo son adaptadores que llaman a funciones puras testeables de `asesor_core`.
- **Parámetros normativos y fiscales en ficheros YAML versionados** (`config/`), nunca en el código. Cada YAML lleva `version`, `validity` (`valid_from`, `valid_to`), `source` y `last_reviewed`. Los parámetros fiscales se organizan **por ejercicio**.
- **Cada regla normativa del YAML lleva `id` y `source`**; los motivos que se muestran al usuario citan ese `id`, y la regla figura en `docs/regulatory_matrix.md`.
- Las decisiones de diseño relevantes se documentan como ADR breves en `docs/adr/`.
- Commits pequeños y frecuentes.

## Datos y cumplimiento

- **Nunca datos reales de clientes.** Solo datos ficticios en `data/examples/`.
- No hagas scraping de Morningstar ni de webs con términos que lo prohíban. Los datos de fondos son un dataset de ejemplo mantenido a mano, detrás de una interfaz (`FundDataProvider`) que permita enchufar una fuente real más adelante.
- Los ISIN de ejemplo son **ficticios pero válidos** (formato y dígito de control correctos, con un prefijo de país no asignado), para que nunca coincidan con un producto real.
- Todas las páginas (y todas las respuestas de la API, en un campo `disclaimer`) muestran el aviso en el idioma elegido: "Herramienta de demostración. No constituye asesoramiento financiero ni fiscal." / "Demonstration tool. It does not constitute financial or tax advice." Los resultados nunca recomiendan productos concretos; una cartera objetivo es siempre un "ejemplo ilustrativo".
- Secretos (p. ej. `AUDIT_HMAC_KEY`) solo en `.env` o en los *secrets* del despliegue, nunca en el repo. `.env.example` lleva valores de demo marcados como tales.
- Si no estás seguro de una regla normativa o fiscal, **no la inventes**: déjala marcada con `# TODO-VERIFY` y dímelo en la parada.

## Comandos habituales

Entorno de desarrollo: Windows con PowerShell 5.1 (no admite `&&`), así que cada comando va en su propia línea.

```powershell
uv sync                         # instalar dependencias
uv run pytest --cov=asesor_core # tests con cobertura
uv run ruff check .
uv run ruff format --check .
uv run pyright
uv run streamlit run app/main.py
uv run uvicorn api.main:app --reload # API en http://localhost:8000/docs
```
