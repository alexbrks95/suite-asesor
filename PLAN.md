# PLAN.md — Suite del Asesor

Una sola aplicación Streamlit de varias páginas que acompaña a un **caso de cliente de principio a fin**:

1. **Idoneidad**: test de idoneidad MiFID II con detección de incoherencias, perfil de riesgo, encaje con el mercado objetivo de cada producto y registro de auditoría a prueba de manipulación.
2. **Cartera**: análisis de la cartera actual del cliente (comisiones, exposición, solapamiento y encaje con su perfil).
3. **Fiscalidad y migración**: simulador de traspaso frente a reembolso (IRPF del ahorro, FIFO) y **plan de migración** de la cartera actual a la cartera objetivo, con su coste fiscal.

Los módulos son independientes y testeables por separado (`asesor_core.suitability`, `.portfolio`, `.tax`). La app solo los encadena: el perfil y la cartera pasan de una página a otra a través del estado de la sesión.

Además, una **API REST con FastAPI** (`api/`) expone el mismo motor para que otros sistemas (un roboadvisor, un CRM, un frontend propio) puedan integrarlo. La API y la app Streamlit son dos adaptadores finos sobre `asesor_core`: ninguno de los dos contiene lógica de negocio.

**Para quién es** (el público es mixto, así que cada módulo debe lucir en los tres frentes):
- *Fintech / roboadvisor*: motor de reglas configurable, funciones puras, API REST documentada con OpenAPI, tests de propiedades, CI y despliegue.
- *Cumplimiento / RegTech*: cada regla enlazada a su fuente normativa, auditoría verificable y seudonimización (RGPD).
- *Banca privada / EAF*: informes PDF, fiscalidad española y un caso de cliente realista.

Cada sesión está pensada para **1–2 horas** y termina con una parada. Formato de cada sesión: objetivo → tareas → ⏸ PARADA (qué revisar, qué tests, commit sugerido).

> **Cómo usar este plan en Claude Code**: abre una sesión nueva por cada sesión del plan y escribe:
> `Lee CLAUDE.md, PLAN.md y PROGRESS.md. Haz solo la sesión X.Y. Respeta las paradas.`

---

## Idiomas y nombres

- El código, los comentarios, los tests y la documentación del repo están **en inglés**. Lo que ve el usuario en el navegador es **bilingüe (español por defecto, inglés)**, con un selector de idioma (detalles en `CLAUDE.md`).
- Este plan sigue en español. Los nombres de funciones y modelos que aparecen en él son descriptivos; en el código se usan estos equivalentes:

| En el plan | En el código |
|---|---|
| `Cuestionario`, `Respuestas`, `PerfilRiesgo` | `Questionnaire`, `Answers`, `RiskProfile` |
| `calcular_perfil`, `detectar_incoherencias`, `Incoherencia` | `compute_risk_profile`, `detect_inconsistencies`, `Inconsistency` |
| `Producto`, `MercadoObjetivo`, `evaluar_encaje`, `Encaje` | `Product`, `TargetMarket`, `assess_fit`, `FitAssessment` |
| `verificar_cadena`, `ResultadoVerificacion` | `verify_chain`, `VerificationResult` |
| `generar_informe_idoneidad` | `build_suitability_report` |
| `Cartera`, `Posicion` | `Portfolio`, `Position` |
| `cuota_ahorro` | `savings_tax` |
| `base_ahorro`, `PerdidaPendiente`, `minimo_personal_familiar` | `savings_base`, `PendingLoss`, `personal_family_minimum` |
| `Lote`, `reembolso_fifo` | `Lot`, `redeem_fifo` |
| `es_traspasable`, `simular` | `is_transferable`, `simulate_transfer_vs_redemption` |
| `planificar_migracion`, `PlanMigracion` | `plan_migration`, `MigrationPlan` |
| páginas `idoneidad`, `auditoria`, `cartera`, `simulador_traspasos`, `plan_migracion` | `app/views/suitability.py`, `audit.py`, `portfolio.py`, `transfer_simulator.py`, `migration_plan.py` |

- Los mensajes de commit sugeridos en las paradas son orientativos: se escriben en inglés (p. ej. `feat(suitability): ...`).

---

## Estructura objetivo

```
apps-financieras/
├── CLAUDE.md  PLAN.md  PROGRESS.md  README.md  pyproject.toml  .env.example
├── core/asesor_core/
│   ├── common/       # i18n (+ locales/es.yaml, en.yaml), config YAML versionada, isin, paths, money, pdf
│   ├── suitability/  # cuestionario, perfil, coherencia, mercado objetivo, encaje, auditoría
│   ├── portfolio/    # FundDataProvider, métricas, comisiones, alertas
│   └── tax/          # savings_tax (IRPF), fifo, traspasos (requisitos, simulador, plan de migración)
├── app/
│   ├── main.py       # st.navigation, selector de idioma y de cliente ficticio, aviso legal
│   ├── state.py      # acceso tipado a st.session_state (idioma, cliente, perfil, cartera)
│   └── views/        # suitability, audit, portfolio, transfer_simulator, migration_plan
├── api/
│   ├── main.py       # FastAPI: /v1, OpenAPI, manejo de errores, parámetro lang
│   ├── schemas.py    # modelos de petición y respuesta (reutilizan los de asesor_core)
│   └── routes/       # suitability, audit, portfolio, tax
├── config/           # suitability_v1.yaml, product_fit_v1.yaml, portfolio_v1.yaml, tax_es.yaml (por ejercicio)
├── data/examples/    # clients.yaml, products.yaml, funds.yaml (todo ficticio, textos en es/en)
├── docs/
│   ├── regulatory_matrix.md  # regla → fuente normativa
│   └── adr/                  # decisiones de diseño
├── tests/
└── .github/workflows/ci.yml
```

---

## FASE 0 — Arranque del repositorio

### Sesión 0.1 — Repositorio, esqueleto y CI
**Tareas**
- **Git y GitHub** (antes que nada):
  - `git init` con la rama `main` (git 2.21 no admite `git init -b`; usar `git checkout -b main` o actualizar git) y un `.gitignore` de Python que incluya `.env`, `.venv/` y los ficheros de auditoría generados.
  - Primer commit solo con `CLAUDE.md`, `PLAN.md` y `PROGRESS.md`: `docs: plan inicial del proyecto`.
  - Crear el repositorio **privado** `suite-asesor` con `gh repo create suite-asesor --private --source . --remote origin` **(pedir confirmación antes)** y `git push -u origin main`.
- `pyproject.toml` con uv. Dependencias: streamlit, plotly, pydantic, pyyaml, pandas, fpdf2, fastapi y uvicorn. Dependencias de desarrollo: pytest, pytest-cov, hypothesis, httpx (para el `TestClient` de FastAPI), ruff y pyright.
- El paquete `asesor_core` (en `core/`) instalado en modo editable, con los subpaquetes `common`, `suitability`, `portfolio` y `tax` vacíos, y un test trivial que los importe.
- `app/main.py` con `st.navigation`, el aviso legal visible y páginas vacías de marcador.
- `api/main.py` con un único endpoint `GET /v1/health` (versión de la API y de los YAML cargados) y su test.
- `.env.example` con `AUDIT_HMAC_KEY` (una clave de demo, indicando que es solo para demostración).
- `PROGRESS.md` con las secciones "Hecho", "Pendiente" y "Decisiones".
- GitHub Actions: `ruff check`, `ruff format --check`, `pyright` y `pytest --cov` en cada push.
- `README.md` provisional: una frase de qué es la suite y el aviso legal.

**⏸ PARADA 0.1**: revisar la estructura; `uv sync` y `uv run pytest` en verde; `uv run streamlit run app/main.py` muestra el aviso y la navegación; `uv run uvicorn api.main:app --reload` y abrir `http://localhost:8000/docs`. Commit: `chore: esqueleto del monorepo con uv, ruff, pyright, pytest, CI y API`. Tras el push, comprobar con `gh run list` (o en la pestaña Actions) que la CI sale en verde.

### Sesión 0.2 — Casos ficticios y base documental
**Tareas**
- `data/examples/clients.yaml` con 3 clientes ficticios identificados por un seudónimo, cada uno con una historia que active funcionalidades distintas:
  - **Conservador** con una cartera cara y muy solapada (para lucir el analizador).
  - **Moderado** con fondos y un ETF (para lucir el límite de los traspasos).
  - **Tolerancia alta y capacidad de pérdidas baja** (para lucir que el perfil es el mínimo de las dos).
- `asesor_core/common/isin.py`: `is_valid_isin(code) -> bool` (formato y dígito de control) y `generate_fictitious_isin(...)` con un prefijo de país no asignado, para que los ISIN de ejemplo sean válidos pero nunca coincidan con un fondo real. `# TODO-VERIFY` el prefijo elegido.
- `asesor_core/common/config.py`: carga de los YAML versionados, que valida que llevan `version`, `validity`, `source` y `last_reviewed`.
- **Idiomas**: `asesor_core/common/i18n.py` con `Language` (es/en), `LocalizedText` (`{es, en}`) y `translate(key, lang, **params)` sobre los catálogos `locales/es.yaml` y `locales/en.yaml`, con un test de paridad de claves y parámetros. Selector de idioma en la barra lateral de la app; la API acepta `lang`.
- Código, comentarios, tests y documentación en inglés (cambio de convención decidido tras la sesión 0.1: se renombra también lo hecho en ella).
- `docs/adr/0000-template.md`, `docs/adr/0001-integrated-flow-and-logic-in-package.md` y `docs/adr/0002-bilingual-ui.md`.
- Esqueleto de `docs/regulatory_matrix.md` (id de regla | descripción | fuente | módulo).
- Tests del validador de ISIN (incluidos ISIN reales conocidos como casos positivos de formato), de la carga de configuración y de los catálogos de idioma.

**⏸ PARADA 0.2**: revisar que los tres casos son verosímiles y cuentan historias distintas; cambiar el idioma en la app y comprobar que cambian la navegación, los títulos y el aviso. Commit: `feat(core): add ISIN validator, versioned config loader, example clients and ES/EN UI` (más el renombrado a inglés de la sesión 0.1).

---

## MÓDULO 1 — Idoneidad MiFID II

**Valor que demuestra**: dominio de MiFID II (idoneidad frente a conveniencia, gobernanza de producto y mercado objetivo, preferencias de sostenibilidad), reglas configurables con su fuente normativa y trazabilidad verificable.

### Sesión 1.1 — Cuestionario, perfil y coherencia
**Tareas**
- `config/suitability_v1.yaml`: las preguntas agrupadas en los cuatro bloques de idoneidad: conocimientos y experiencia; situación financiera (incluida la capacidad de soportar pérdidas); objetivos de inversión (horizonte y tolerancia al riesgo); y preferencias de sostenibilidad. Cada respuesta tiene una puntuación. **Cada regla lleva `id` y `source`** (artículo o directriz).
- Modelos Pydantic: `Cuestionario`, `Respuestas` y `PerfilRiesgo` (escala de 1 a 5: conservador → agresivo, con desglose por dimensión).
- `calcular_perfil(respuestas, config) -> PerfilRiesgo`:
  - **El perfil final es el mínimo** entre la tolerancia declarada y la capacidad real de pérdidas.
  - Los conocimientos insuficientes bloquean los productos complejos.
- `detectar_incoherencias(respuestas, config) -> list[Incoherencia]`: reglas de contradicción definidas en el YAML (p. ej. "sin experiencia" pero "opera con derivados a menudo"; "horizonte de 1 año" y "objetivo de jubilación dentro de 30 años"). Las directrices de ESMA sobre idoneidad piden comprobar que la información es fiable y coherente (`# TODO-VERIFY` la referencia exacta). Una evaluación con incoherencias queda marcada como **pendiente de aclarar**.
- Tests: un caso por regla, casos límite (tolerancia alta y capacidad baja) y una **propiedad con hypothesis**: el perfil nunca supera la capacidad de pérdidas.

**⏸ PARADA 1.1**: revisar el YAML (que las preguntas tengan sentido normativo) y las reglas de incoherencia. Commit: `feat(idoneidad): cuestionario configurable, cálculo del perfil y detección de incoherencias`.

### Sesión 1.2 — Mercado objetivo y encaje de productos
**Tareas**
- Modelo `Producto` (ISIN, nombre, SRI de 1 a 7, complejo sí/no, horizonte recomendado, clasificación SFDR art. 6/8/9, % alineado con la taxonomía, % de inversión sostenible, si considera las PIA) con un `MercadoObjetivo` según la gobernanza de producto de MiFID II: tipo de cliente, conocimientos y experiencia, capacidad de soportar pérdidas, tolerancia al riesgo, objetivos, horizonte y sostenibilidad (`# TODO-VERIFY` los campos frente al modelo de datos europeo de producto, EMT).
- Preferencias de sostenibilidad del cliente según el Reglamento Delegado (UE) 2021/1253: % mínimo alineado con la taxonomía, % mínimo de inversión sostenible (SFDR) y consideración de las PIA (`# TODO-VERIFY`).
- `evaluar_encaje(perfil, producto, config) -> Encaje`: adecuado / no adecuado, con una lista de motivos legibles que **citan el `id` de la regla** que los provoca. La tabla "perfil → SRI máximo" va en el YAML.
- `data/examples/products.yaml`: unos 10 productos variados con ISIN ficticios válidos.
- Un test que recorre todas las reglas del YAML y comprueba que tienen `source` y aparecen en `docs/regulatory_matrix.md`.
- Tests: un caso por dimensión del mercado objetivo y el horizonte justo en el límite.

**⏸ PARADA 1.2**: revisar los motivos de los rechazos y la matriz normativa. Commit: `feat(idoneidad): mercado objetivo, sostenibilidad y encaje trazable`.

### Sesión 1.3 — Registro de auditoría a prueba de manipulación
**Tareas**
- `asesor_core/suitability/audit.py`: registro de solo añadir en JSONL. Cada entrada guarda la marca de tiempo, la versión del cuestionario, el seudónimo del cliente (UUID), el **HMAC-SHA256** de las respuestas (clave tomada de `AUDIT_HMAC_KEY`), el perfil resultante y el hash de la entrada anterior.
- **Serialización canónica** (JSON con claves ordenadas y separadores fijos) antes de calcular cualquier hash.
- **Ancla**: un fichero aparte guarda el hash y el número de la última entrada, y se actualiza con cada escritura. Sin ancla, borrar las últimas líneas no se detecta.
- `verificar_cadena(ruta_registro, ruta_ancla) -> ResultadoVerificacion`: indica qué entrada se ha alterado y de qué manera.
- ADR `0003-audit-retention-vs-erasure.md`: MiFID II obliga a conservar la evaluación y el RGPD da derecho a suprimir los datos. Por qué el registro solo guarda un HMAC y no las respuestas, por qué un hash sin clave no seudonimiza (las respuestas posibles son pocas y se pueden probar todas) y cómo evolucionaría el diseño (respuestas cifradas aparte y borrado criptográfico).
- Tests: cadena válida; una línea modificada; una línea borrada en medio; **las últimas líneas truncadas**; dos líneas reordenadas; una clave distinta.

**⏸ PARADA 1.3**: editar a mano una línea del JSONL de prueba y borrar la última, y comprobar que la verificación falla en los dos casos. Commit: `feat(idoneidad): registro de auditoría encadenado con HMAC y ancla`.

### Sesión 1.4 — Páginas de Idoneidad y Auditoría
**Tareas**
- `app/state.py` (creado en la 0.2 con el idioma): lectura y escritura tipadas del cliente activo, su perfil y su cartera en `st.session_state`, con exportación e importación en JSON como función extra.
- Página Idoneidad: el cuestionario por pasos (un bloque por pantalla, con barra de progreso), aviso si hay incoherencias, el resultado con el perfil y su explicación por dimensión, y el encaje con los productos de ejemplo (adecuado / no adecuado, con los motivos y el id de cada regla).
- Página Auditoría: lista de evaluaciones y botón "Verificar integridad".
- Aviso legal visible en todas las páginas.

**⏸ PARADA 1.4**: `uv run streamlit run app/main.py`; hacer el test con el cliente conservador y con el de tolerancia alta y capacidad baja; comprobar que los productos cambian de estado y que una respuesta contradictoria se marca. Commit: `feat(app): páginas de idoneidad y auditoría`.

### Sesión 1.5 — Informe PDF y cierre del módulo
**Tareas**
- `asesor_core/common/pdf.py` con fpdf2: una plantilla base reutilizable (cabecera, aviso legal, títulos, tablas y pie con la versión y el hash) con un aspecto sobrio, como el de una entidad. Fuente TTF incluida en el repo para que se vean bien los acentos y el símbolo del euro. Los textos del informe salen del catálogo de idioma, en el idioma elegido en la app.
- `generar_informe_idoneidad(...) -> bytes`: el perfil, las respuestas resumidas, las incoherencias si las hay, los productos evaluados con sus motivos, el hash de la entrada de auditoría y la versión del cuestionario.
- Botón de descarga en la página.
- `docs/suitability.md`: el problema de negocio, la **diferencia entre idoneidad y conveniencia**, qué hace el módulo y las decisiones de diseño (perfil = mínimo, reglas en YAML con su fuente, mercado objetivo, cadena con HMAC y ancla).
- Actualizar `PROGRESS.md`.

**⏸ PARADA 1.5**: abrir el PDF y revisar su aspecto y los caracteres especiales (€, ñ, tildes). Commit: `feat(core): generador de PDF` + `feat(idoneidad): informe de idoneidad` + `docs(idoneidad): documentación del módulo`.

---

## MÓDULO 2 — Análisis de la cartera actual

**Valor que demuestra**: análisis cuantitativo de carteras, una capa de datos desacoplada y la integración con el perfil del cliente.

### Sesión 2.1 — Datos de fondos y métricas base
**Tareas**
- `asesor_core/portfolio/data.py`: interfaz `FundDataProvider` (protocolo) con `get_fund(isin)` y una implementación `LocalFundDataProvider` que lee `data/examples/funds.yaml`.
- Dataset de unos 12 fondos ficticios pero verosímiles: indexados MSCI World, S&P 500 y emergentes, renta fija a corto plazo, value europeo, monetario… Debe incluir **al menos un ETF** y **fondos extranjeros con y sin los requisitos de traspaso**. Para cada fondo: ISIN ficticio válido, nombre, gestora ficticia, TER, SRI, mercado objetivo, domicilio, si es ETF, si está registrado en la CNMV, nº de partícipes, distribución por región y sector, y las 10 primeras posiciones con su peso.
- Modelo `Cartera` con posiciones y **lotes** (fecha, participaciones y precio de compra), que necesita el plan de migración.
- `asesor_core/portfolio/metrics.py`: validación de pesos (deben sumar 100 %), TER ponderado, exposición agregada por región y sector, y **solapamiento** entre fondos (matriz por pares a partir de las posiciones comunes). Se documenta que es una **cota inferior**, porque solo se conocen las 10 primeras posiciones.
- Tests de cada cálculo con carteras de 1 y de 3 fondos.

**⏸ PARADA 2.1**: revisar que el dataset es verosímil y cuadrar a mano los cálculos de un caso sencillo. Commit: `feat(analizador): proveedor de datos, cartera con lotes y métricas`.

### Sesión 2.2 — Comisiones, riesgo, encaje y alertas
**Tareas**
- Proyección del **coste de las comisiones a 10, 20 y 30 años** (la cartera actual frente a la misma con un TER de referencia configurable, por defecto 0,2 %), en euros.
- **Indicador de riesgo orientativo** de la cartera. El SRI se asigna por tramos de volatilidad y no se puede promediar: la media ponderada se muestra solo como indicador aproximado y se explica así en la interfaz (`# TODO-VERIFY`).
- Encaje con el perfil del cliente reutilizando `evaluar_encaje`, fondo a fondo y a nivel de cartera.
- **Índice replicado** (`tracked_index`, vacío en los fondos de gestión activa) en cada fondo de `funds.yaml`. El solapamiento con las 10 primeras posiciones es una cota inferior y se queda corto con fondos casi idénticos (el indexado y el ETF del MSCI World del caso 2 dan ~27 %; los fondos del caso 1 comparten 8 de 10 nombres con un 19 %). Por eso las alertas de solapamiento miran tres cosas: el % de solapamiento, el **mismo índice de referencia** y el **número de posiciones comunes** entre las 10 primeras.
- Alertas basadas en reglas, con los umbrales en `config/portfolio_v1.yaml` (junto con las hipótesis de las comisiones y las reglas de encaje de la cartera): "Solapamiento alto entre X e Y", "X e Y replican el mismo índice", "El 60 % está en EE. UU.", "El TER está por encima del 1 %"… En lenguaje claro y **sin recomendar productos concretos**.
- Tests.

**⏸ PARADA 2.2**: probar con la cartera concentrada del cliente conservador y con una diversificada; revisar que las alertas tienen sentido. Commit: `feat(analizador): coste de comisiones, riesgo orientativo, encaje y alertas`.

### Sesión 2.3 — Página Cartera e informe
**Tareas**
- Página Cartera: carga la cartera del cliente activo o permite editarla (tabla editable con ISIN, pesos y lotes); gráficos de quesito por región y sector; mapa de calor del solapamiento; gráfico del coste de comisiones; encaje con el perfil calculado en la página de Idoneidad (o elegido a mano si no lo hay); y alertas.
- Informe PDF de la cartera con `common/pdf.py`.
- `docs/portfolio.md` y `PROGRESS.md`.

**⏸ PARADA 2.3**: flujo: test de idoneidad → página Cartera con el mismo cliente → el encaje usa su perfil sin exportar nada. Commit: `feat(app): página de análisis de cartera e informe PDF` + `docs(analizador): documentación del módulo`.

### Sesión 2.4 — Series históricas sintéticas
Las rentabilidades, la volatilidad, alpha, beta, el tracking error y la correlación necesitan series de valor liquidativo. Los fondos son ficticios, así que las series también: **sintéticas, reproducibles y coherentes con cada fondo**.

**Tareas**
- Campo `benchmark` en cada fondo de `funds.yaml`: el índice de referencia con el que se compara (en los indexados, el mismo que `tracked_index`). Los índices son series sintéticas con nombre de índice real, igual que las posiciones.
- `scripts/generate_nav_history.py` con semilla fija: **10 años de datos mensuales** a partir de un modelo de factores (renta variable por región, renta fija, liquidez) más un ruido propio de cada fondo. Reglas:
  - un indexado sigue a su índice menos su TER, con un error de seguimiento pequeño;
  - un fondo activo, a su índice con un tracking error mayor;
  - la volatilidad anualizada de cada fondo cae en el tramo de su SRI;
  - el último valor coincide con el `nav` y la `nav_date` del fondo.
- Al menos un fondo con historia más corta (lanzado hace menos de 5 años), para que los periodos sin datos salgan como "N/D" y no como cero.
- Los ficheros generados se versionan en `data/examples/` (valores liquidativos de los fondos, índices y tipo sin riesgo mensual). El script los regenera iguales.
- `FundDataProvider` añade `get_nav_history(isin)`, `get_benchmark_history(benchmark)` y `get_risk_free_history()`, con validación al cargar: fechas de fin de mes consecutivas, valores positivos y último valor igual al `nav`.
- **Serie de la cartera**: simulación con los **pesos actuales** reequilibrados cada mes. No es la rentabilidad que ha obtenido el cliente (para eso harían falta las fechas de sus compras y sus flujos: rentabilidad ponderada por dinero). Se dice así en la interfaz y en `docs/portfolio.md`. El **índice compuesto** de la cartera se calcula igual, con los índices de sus fondos ponderados por su peso.
- Tests: reproducibilidad del script, coherencia volatilidad–SRI, correlación ≈ 1 entre los dos fondos que replican el MSCI World y baja entre la renta fija y la renta variable, y la serie de la cartera cuadrada a mano en un caso de 2 fondos.

**⏸ PARADA 2.4**: revisar que las series son verosímiles (un gráfico rápido de cada fondo frente a su índice). Commit: `feat(portfolio): synthetic NAV and benchmark history`.

### Sesión 2.5 — Rentabilidad, riesgo y correlación
**Tareas**
- `portfolio/performance.py`, con datos mensuales:
  - **Rentabilidad** en lo que va de año y a 1, 3, 5 y 10 años (acumulada y anualizada a partir de 1 año), más la de cada año natural.
  - **Volatilidad** anualizada (desviación típica mensual × √12) a 1, 3 y 5 años.
  - **Alpha** (de Jensen, anualizada, con el tipo sin riesgo), **beta**, **tracking error** anualizado y ratio de información; también el ratio de Sharpe y la caída máxima.
  - Cada fondo frente a su índice y la cartera frente a su índice compuesto. Por defecto, a 3 años (36 meses, lo habitual en las fichas de los fondos).
  - Un periodo sin datos suficientes da "N/D", nunca un número.
- **Correlación** entre cada par de fondos (rentabilidades mensuales, a 3 años por defecto) como **medida principal de la diversificación**, junto con el **ratio de diversificación** (volatilidad media ponderada de los fondos ÷ volatilidad de la cartera).
- **Solapamiento redefinido como posiciones repetidas**: qué empresas o bonos aparecen en las 10 primeras de varios fondos, en qué fondos y con qué peso conjunto en la cartera.
- **Riesgo orientativo con volatilidad**: la clase de riesgo de mercado que corresponde a la volatilidad de la cartera (tramos de volatilidad del SRI de PRIIPs en el YAML, `# TODO-VERIFY` del Reglamento Delegado 2017/653, anexo II; sin riesgo de crédito). Sustituye al SRI medio ponderado, y PF-RISK pasa a usarla.
- Alertas en `portfolio_v1.yaml`:
  - **ALR-CORR**: dos fondos con correlación ≥ 0,90 a 3 años. Por cada par de fondos sale una sola alerta: ALR-IDX tiene prioridad sobre ALR-CORR.
  - **ALR-HLD**: una misma posición pesa ≥ 5 % de la cartera sumando varios fondos. Sustituye a ALR-OVL, que medía pares de fondos.
  - Umbrales configurables, con su fuente ("Internal policy (demo)") y en la matriz normativa.
- Tests: cálculos cuadrados a mano con series pequeñas; propiedades con hypothesis (beta de un fondo frente a sí mismo = 1 y TE = 0; la correlación está entre −1 y 1 y la matriz es simétrica; la volatilidad de la cartera nunca supera la media ponderada de las volatilidades).

**⏸ PARADA 2.5**: revisar las métricas del caso 2 (los dos fondos del MSCI World) y del caso 1 (los mixtos que se parecen). Commit: `feat(portfolio): performance, risk, correlation and volatility-based risk class`.

### Sesión 2.6 — Costes: efecto acumulado y si se justifican
Comparar los gastos con un TER de referencia del 0,2 % supone que la alternativa es siempre una cartera indexada: penaliza la gestión activa que aporta (p. ej. en renta fija) y no es neutral. La sección se replantea en dos preguntas distintas.

**Tareas**
- **Efecto acumulado de los costes**: la cartera con sus gastos actuales frente a la misma cartera **sin gastos**, a 10, 20 y 30 años, con la misma rentabilidad bruta supuesta. En euros (coste acumulado) y como **reducción de rentabilidad** anual. Sustituye a la comparación con el TER de referencia, que desaparece del YAML. Base normativa: ilustración del efecto acumulado de los costes sobre la rentabilidad (Reglamento Delegado 2017/565, art. 50, `# TODO-VERIFY`). Se dice que solo se cuentan los gastos corrientes (TER): no las comisiones de suscripción y reembolso, los costes de transacción ni la comisión de asesoramiento.
- **¿Se justifica el coste?**, fondo a fondo frente a **su propio índice**: TER, rentabilidad neta frente al índice a 3 y 5 años, alpha neto y ratio de información (de `performance.py`). Un fondo con alpha neto positivo cubre su TER con lo que aporta; con alpha negativo, el coste no se ve compensado en ese periodo. Siempre con el aviso de que son resultados pasados y sintéticos.
- **TER de referencia por categoría** en `portfolio_v1.yaml` (p. ej. RF corto plazo, RF activa, mixtos, RV índice, RV activa, alternativos), como política interna de demo, con su fuente. Cada fondo de `funds.yaml` declara su categoría.
- **ALR-TER redefinida**: un fondo con TER por encima de la referencia de su categoría **y** alpha neto negativo a 5 años (o a 3 si no tiene 5): coste alto no justificado por los resultados. Sustituye a "TER de la cartera > 1,50 %". Matriz normativa actualizada.
- **Datos de demo**: un fondo nuevo de **renta fija de gestión activa** (ISIN ficticio, SRI 2–3, TER más alto que el indexado) y alpha bruto suficiente en uno o dos fondos activos (la RF activa y el value europeo) para que la demo enseñe los dos casos: TER alto justificado y no justificado. Regenerar las series con el script y pasar otra vez los controles de verosimilitud.
- Tests: coste acumulado cuadrado a mano (sin gastos el coste es cero; el coste crece con el horizonte), reducción de rentabilidad igual al TER con rentabilidad fija, ALR-TER solo cuando se dan las dos condiciones, y un fondo sin 3 años de historia no activa la alerta (sin datos no se juzga).

**⏸ PARADA 2.6**: revisar con los tres casos qué fondos justifican su coste y cuáles no, y que la sección no recomiende productos. Commit: `feat(portfolio): cumulative cost effect and cost justification by category`.

### Sesión 2.7 — Página Cartera e informe con rentabilidad, riesgo y costes
**Tareas**
- En la página Cartera:
  - tabla de rentabilidades por periodo (fondos, cartera e índice compuesto) y gráfico de evolución en base 100;
  - tabla de volatilidad, alpha, beta, TE, Sharpe y caída máxima, con selector de periodo (1, 3 o 5 años);
  - **mapa de calor de la correlación** como gráfico principal de diversificación;
  - tabla de posiciones repetidas en lugar del mapa de calor del solapamiento;
  - sección de costes nueva: gráfico y tabla del efecto acumulado, y tabla de si se justifica el coste de cada fondo (sustituye al gráfico frente al TER de referencia);
  - nota visible de que la serie de la cartera es una simulación con los pesos actuales y de que los datos son sintéticos.
- El informe PDF incluye lo mismo (tablas y barras, sin imágenes de los gráficos).
- `docs/portfolio.md`, la matriz normativa y `PROGRESS.md`.

**⏸ PARADA 2.7**: con los tres casos, comprobar que la correlación explica mejor que el solapamiento la falsa diversificación del caso 2, y que la sección de costes se entiende sin compararla con una cartera indexada. Commit: `feat(app): performance, risk and correlation in the portfolio page and report` + `docs(portfolio): performance and risk metrics`.

---

## MÓDULO 3 — Fiscalidad y plan de migración

**Valor que demuestra**: conocimiento fiscal específico de España (traspasos, FIFO, base del ahorro) aplicado a una decisión real del asesor: cómo pasar de la cartera actual a la recomendada con el menor coste fiscal.

### Sesión 3.1 — IRPF del ahorro
**Tareas**
- `config/tax_es.yaml` **organizado por ejercicio**. Desde 2025: 19 / 21 / 23 / 27 / 30 %, con cortes en 6.000 / 50.000 / 200.000 / 300.000 €. El ejercicio 2026 lleva `# TODO-VERIFY` frente a la fuente oficial (AEAT).
- `asesor_core/tax/savings_tax.py`: `cuota_ahorro(base, ejercicio, otras_rentas_ahorro=0) -> Decimal`. Devuelve la cuota **incremental** que corresponde a `base` cuando ese año ya hay `otras_rentas_ahorro`, aplicando los tramos de forma progresiva.
- Tests: cuota en cada límite de tramo, base cero y base negativa. Propiedades con hypothesis: la cuota es monótona, el tipo marginal no supera el máximo del YAML y la cuota con otras rentas es mayor o igual que sin ellas.

**⏸ PARADA 3.1**: revisar los tramos frente a la fuente oficial. Commit: `feat(fiscal): tramos del IRPF del ahorro por ejercicio`.

### Sesión 3.1b — Base del ahorro: compensación y mínimo personal
Añadida tras la parada 3.1. `savings_tax` no cambia: sigue recibiendo la base ya neta; esta sesión añade la capa que la calcula.

**Tareas**
- Verificar antes en el BOE (texto consolidado de la Ley 35/2006) los arts. 46, 49, 56–61 y 66.1.2º/76.2º, en particular el **orden** en que se aplican los saldos negativos de ejercicios anteriores. Lo que no quede claro, con `# TODO-VERIFY`.
- **Integración y compensación (art. 49)**, en `asesor_core/tax/savings_base.py`: `base_ahorro(rendimientos, ganancias_perdidas, perdidas_pendientes, ejercicio)`.
  - Dos partes: rendimientos del capital mobiliario (art. 25.1–3: intereses, dividendos) y ganancias y pérdidas patrimoniales por transmisiones (reembolsos de fondos).
  - El saldo negativo de cada parte compensa el positivo de la otra **hasta el 25 %** de este; lo que sobra se arrastra a los **4 años siguientes**.
  - Entrada: saldos del ejercicio y `PerdidaPendiente` (ejercicio de origen, parte e importe). Salida: base del ahorro, compensaciones aplicadas (para explicarlas) y pérdidas que siguen pendientes, con las caducadas aparte.
  - Parámetros (25 %, 4 años) en `config/tax_es.yaml` por ejercicio, con la regla `TAX-INT`.
- **Mínimo personal y familiar sobre la base del ahorro (arts. 56–61, 66.1.2º y 76.2º)**: `minimo_personal_familiar(...)` con los importes **estatales** (contribuyente, incremento por edad, descendientes, ascendientes y discapacidad) en el YAML por ejercicio, regla `TAX-MIN`.
  - El mínimo se aplica primero a la base liquidable general y el resto a la del ahorro, así que hace falta la base general del cliente como dato.
  - La cuota del ahorro pasa a ser la de la escala sobre la base menos la de la escala sobre la parte del mínimo que va al ahorro (sin bajar de cero).
  - Los mínimos autonómicos (las comunidades pueden cambiarlos para la mitad autonómica) quedan fuera y documentados.
- Corregir en la matriz la nota del art. 66.2: la escala de los contribuyentes residentes en el extranjero tiene los mismos tipos totales (íntegramente estatal), así que no cambia el resultado; los no residentes tributan por el IRNR, fuera del alcance.
- Siguen fuera, documentadas: las deducciones de la cuota y el IRNR.
- Tests: compensación por debajo y por encima del 25 % en los dos sentidos; arrastre y caducidad a los 4 años; orden de aplicación; mínimo absorbido por la base general, repartido entre las dos y entero en la del ahorro. Propiedades con hypothesis: la compensación entre partes nunca supera el 25 %; ninguna pérdida desaparece sin aplicarse o caducar; el mínimo nunca hace la cuota negativa ni la sube.

**⏸ PARADA 3.1b**: cuadrar a mano un caso con pérdidas de años anteriores y otro con mínimo repartido. Commit: `feat(tax): savings base offsetting and personal minimum`.

### Sesión 3.2 — FIFO, requisitos del traspaso y simulador
**Tareas**
- `asesor_core/tax/fifo.py`: `reembolso_fifo(lotes, participaciones, precio) -> (ganancia, lotes_restantes)`. Propiedad: se conservan las participaciones.
- `asesor_core/tax/transfers.py`:
  - `es_traspasable(fondo) -> (bool, motivos)`, con los requisitos del régimen de diferimiento del art. 94 LIRPF: IIC españolas; en las extranjeras, que estén registradas en la CNMV y tengan más de 500 partícipes; los ETF quedan fuera por regla general. Todo con `# TODO-VERIFY` y con su fuente.
  - `simular(...)`: compara dos escenarios a N años con capital inicial, aportaciones periódicas, rentabilidad anual esperada, TER de cada fondo, número de cambios de fondo, ejercicio fiscal y otras rentas del ahorro del cliente:
    - **A, traspaso**: no se tributa en cada cambio. Se muestran el patrimonio **antes y después** del reembolso final.
    - **B, reembolso y reinversión**: se tributa en cada cambio (con el efecto de los tramos) y se reinvierte el neto. Las pérdidas se compensan dentro del mismo ejercicio.
  - En un docstring se documentan los límites del modelo, sin implementarlos: la compensación de pérdidas entre ejercicios (4 años, 25 % entre rendimientos y ganancias) y la regla de los 2 meses con valores homogéneos, ambas con `# TODO-VERIFY`.
- Salida: serie anual de ambos escenarios, impuestos pagados, patrimonio final y diferencia en euros y en %.
- Tests: FIFO con varios lotes; sin cambios de fondo, A y B coinciden tras el reembolso final; con rentabilidad 0, no hay impuestos; con rentabilidad negativa, no hay impuestos y las pérdidas quedan registradas; un ETF no es traspasable.

**⏸ PARADA 3.2**: cuadrar a mano en una hoja de cálculo un caso sencillo (p. ej. 10.000 €, 7 % anual, 2 cambios, 15 años). Commit: `feat(fiscal): FIFO, requisitos del traspaso y simulador de escenarios`.

### Sesión 3.3 — Plan de migración
**Tareas**
- `asesor_core/tax/migration.py`: `planificar_migracion(cartera_actual, cartera_objetivo, ejercicio, otras_rentas) -> PlanMigracion`. Para cada fondo de origen:
  - si el origen y el destino son traspasables → **traspaso**, sin coste fiscal (se mantienen la antigüedad y el coste de adquisición);
  - si no → **venta** con ganancia o pérdida por FIFO, y la cuota resultante.
- El plan incluye una tabla de movimientos, el coste fiscal total, el coste fiscal que se evita gracias a los traspasos y alertas (ETF en origen, con el régimen transitorio de los ETF extranjeros comprados antes de 2022; venta con pérdidas de un fondo que esté en la cartera objetivo o comprado en los dos meses anteriores: regla de recompra del art. 33.5.f, verificada en la 3.2).
- La cartera objetivo se escribe a mano o sale de los productos adecuados para el perfil, y se presenta como "ejemplo ilustrativo", **no como una recomendación**.
- Tests: migración solo con traspasos (coste 0), migración con un ETF (tributa), compensación de una ganancia y una pérdida en el mismo plan.

**⏸ PARADA 3.3**: revisar a mano el plan de migración del cliente moderado (el que tiene un ETF). Commit: `feat(fiscal): plan de migración de cartera con coste fiscal`.

### Sesión 3.4 — Páginas de Simulador y Plan de migración
**Tareas**
- Página Simulador: parámetros en la barra lateral; gráfico Plotly con las dos curvas; tarjetas con "Ahorro por traspasar", "Impuestos diferidos" y "Patrimonio final"; tabla anual que se puede desplegar; y una sección "¿Cuándo se puede traspasar?" con los requisitos en lenguaje claro.
- Página Plan de migración: la cartera actual del cliente activo, el editor de la cartera objetivo, la tabla de movimientos (traspaso o venta), el coste fiscal y las alertas.
- PDF de los dos con `common/pdf.py`.
- `docs/tax.md` y `PROGRESS.md`.

**⏸ PARADA 3.4**: jugar con los parámetros y comprobar que se cumple la intuición (más cambios y más rentabilidad agrandan la diferencia; las otras rentas del ahorro encarecen el escenario B). Commit: `feat(app): páginas de simulador y plan de migración` + `docs(fiscal): documentación del módulo`.

---

## MÓDULO 4 — API REST

**Valor que demuestra**: el motor no está atado a Streamlit. Se puede integrar en un roboadvisor, un CRM o un frontend propio mediante un contrato documentado, versionado y testeado.

### Sesión 4.1 — Endpoints de idoneidad, auditoría y cartera
**Tareas**
- `api/schemas.py`: modelos de petición y respuesta. Se reutilizan los modelos Pydantic de `asesor_core` siempre que se pueda, para no duplicar tipos. Toda respuesta incluye un campo `disclaimer` con el aviso legal en el idioma pedido (`lang`) y la `version` de la configuración usada.
- Rutas bajo `/v1` (funciones finas que solo validan, llaman a `asesor_core` y devuelven el resultado):
  - `GET /v1/suitability/questionnaire`: el cuestionario vigente con su versión.
  - `POST /v1/suitability/profile`: respuestas → perfil + incoherencias.
  - `POST /v1/suitability/fit`: perfil + ISIN o producto → encaje con los motivos y el id de cada regla.
  - `POST /v1/suitability/assessments`: registra la evaluación en la auditoría y devuelve el hash de la entrada.
  - `GET /v1/audit/verification`: resultado de `verificar_cadena`.
  - `POST /v1/portfolio/analysis`: cartera (+ perfil opcional) → métricas, coste de comisiones, encaje y alertas.
- Errores con el formato *problem details* (RFC 9457): ISIN no válido o desconocido, pesos que no suman 100 %, versión de cuestionario no vigente.
- Tests con `TestClient`: un caso feliz y uno de error por endpoint, y una comprobación de que la API devuelve exactamente lo mismo que llamar a `asesor_core` directamente.

**⏸ PARADA 4.1**: `uv run uvicorn api.main:app --reload`, abrir `/docs` y calcular el perfil del cliente conservador desde ahí. Commit: `feat(api): endpoints de idoneidad, auditoría y cartera`.

### Sesión 4.2 — Endpoints fiscales y contrato
**Tareas**
- `POST /v1/tax/savings-tax`, `POST /v1/tax/transfer-simulation`, `POST /v1/tax/migration-plan` y `GET /v1/funds/{isin}/transferability`.
- `POST /v1/reports/{kind}`: devuelve el PDF (`application/pdf`) reutilizando los generadores de `common/pdf.py`.
- Importes en euros serializados como **cadena decimal** (no como float) para no perder precisión. Se documenta en un ADR (`0004-api-amounts-as-strings.md`).
- Metadatos OpenAPI cuidados: descripción de cada endpoint en inglés, ejemplos con los clientes ficticios y etiquetas por módulo.
- **Test de contrato**: se guarda una instantánea de `openapi.json` en `tests/` y un test falla si cambia sin actualizarla a propósito.
- `docs/api.md`: cómo arrancarla, ejemplos con `curl` (en PowerShell, `Invoke-RestMethod`) y la política de versionado.

**⏸ PARADA 4.2**: lanzar desde `/docs` el plan de migración del cliente moderado y descargar un informe PDF. Commit: `feat(api): endpoints fiscales, informes y test de contrato` + `docs(api): documentación de la API`.

---

## FASE FINAL — Escaparate

### Sesión F.1 — Caso completo, README y pulido
**Tareas**
- En Inicio, un **recorrido guiado** del caso completo con un cliente de ejemplo: idoneidad → análisis de su cartera → plan de migración → descarga de los informes.
- `README.md` de la raíz: un párrafo de presentación (perfil de ingeniería de software y MiFID II); una tabla de los módulos con su problema, su página y una captura; un diagrama de arquitectura (Mermaid) con el paquete y sus dos adaptadores (app Streamlit y API); una sección sobre la API con una captura de `/docs`; una sección "Seguridad y cumplimiento" (datos ficticios, seudonimización con HMAC, cadena de auditoría con ancla, parámetros versionados con su fuente, matriz normativa); enlaces a los ADR; y cómo ejecutarlo.
- Cobertura de tests de `asesor_core` ≥ 85 % (umbral en la CI). Sin avisos de ruff ni de pyright.
- Preguntar si el repositorio pasa a **público** (`gh repo edit --visibility public`). Antes, revisar que el historial no contiene secretos ni datos que no sean ficticios.
- Revisar todos los `TODO-VERIFY` y presentármelos en una lista.

**⏸ PARADA F.1**: leer el README como si fuera el reclutador de una entidad. Commit: `docs: README principal de la suite`.

### Sesión F.2 — Despliegue y demo
**Tareas**
- Desplegar en Streamlit Community Cloud. Lee las dependencias de `uv.lock` (es el primer fichero que busca), así que no hace falta exportar un `requirements.txt` (comprobado en su documentación el 2026-12-08). Fijar la versión de Python 3.12 en la configuración avanzada del despliegue.
- Clave HMAC de demo configurada como *secret* del despliegue, nunca en el repo.
- Grabar un GIF del recorrido completo y enlazarlo en el README.
- Rehacer las 7 capturas de `docs/images/`: todavía muestran los ISIN ficticios con el prefijo antiguo `ZZ` (ahora `AA`).
- API: Streamlit Community Cloud no aloja FastAPI. Por defecto la API se documenta para ejecutarla en local; desplegarla aparte (p. ej. en Render) es opcional y hay que preguntarlo en la parada. Plan gratuito de Render (comprobado el 2026-12-08): se duerme tras 15 minutos sin peticiones y tarda alrededor de un minuto en volver; 750 horas al mes; disco efímero, así que el registro de auditoría de la API se perdería en cada reinicio (habría que avisarlo o usar un disco o una base de datos externos).

**⏸ PARADA F.2**: abrir la URL pública en una ventana de incógnito y hacer el recorrido completo. Commit: `chore: despliegue en Streamlit Community Cloud` + `docs: GIF de demostración`.

---

## Resumen de sesiones

| Sesión | Contenido |
|---|---|
| 0.1–0.2 | Esqueleto, CI, casos ficticios y base documental |
| 1.1–1.5 | Idoneidad: perfil, coherencia, mercado objetivo, auditoría, páginas y PDF |
| 2.1–2.3 | Cartera: datos, métricas, comisiones, encaje, alertas, página y PDF |
| 2.4–2.7 | Cartera: series sintéticas, rentabilidad y riesgo por periodos, alpha, beta, TE, correlación, costes y si se justifican, página y PDF |
| 3.1–3.4 (con 3.1b) | Fiscalidad: IRPF, base del ahorro (compensación y mínimo personal), FIFO, simulador, plan de migración, páginas y PDF |
| 4.1–4.2 | API REST: endpoints, errores, informes PDF y test de contrato |
| F.1–F.2 | Caso completo, README, despliegue y demo |
