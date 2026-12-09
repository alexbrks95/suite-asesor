# Suite del Asesor

[English](README.md) · **Español**

[![CI](https://github.com/alexbrks95/suite-asesor/actions/workflows/ci.yml/badge.svg)](https://github.com/alexbrks95/suite-asesor/actions/workflows/ci.yml) [![Licencia: MIT](https://img.shields.io/badge/licencia-MIT-blue.svg)](LICENSE)

Una herramienta para asesores financieros en España que sigue un caso de cliente de principio a fin: la **evaluación de idoneidad MiFID II**, el **análisis de su cartera actual** y un **plan de migración** a una cartera objetivo con su **coste fiscal** en el IRPF (traspasos de fondos y rentas del ahorro). Está hecha como software para una entidad regulada: cada regla que aplica tiene un identificador y el artículo o la directriz de la que sale, cada parámetro normativo y fiscal está en un fichero YAML versionado con su fuente, las evaluaciones registradas van a un registro de auditoría a prueba de manipulaciones, y el mismo motor, con sus tests, da servicio a una app Streamlit bilingüe (español e inglés) y a una API REST.

> ⚠️ **Herramienta de demostración. No constituye asesoramiento financiero ni fiscal.** Todos los datos de clientes, fondos y mercado son ficticios. Una cartera objetivo es siempre un ejemplo ilustrativo, nunca una recomendación de productos concretos.

**Demo en vivo: <https://suite-asesor.streamlit.app>** (si nadie la ha abierto en un rato, puede tardar un minuto en arrancar).

![Recorrido de un caso de cliente: test de idoneidad, registro de auditoría, análisis de cartera, simulador de traspasos, plan de migración e informes](docs/images/walkthrough.gif)

### Qué demuestra

- **MiFID II aplicada.** Un test de idoneidad cuyo perfil nunca supera lo que el cliente puede soportar, el encaje de cada producto con su mercado objetivo y con las preferencias de sostenibilidad del cliente, y un registro a prueba de manipulaciones de cada evaluación. Cada regla cita su artículo o directriz de ESMA.
- **Fiscalidad española de fondos.** Traspasos sin tributar (Ley 35/2006, art. 94) frente a la venta, ganancias y pérdidas por FIFO, la escala progresiva del ahorro y las reglas de pérdidas con recompra, en un plan de migración con su coste fiscal.
- **Ingeniería para una entidad regulada.** La lógica de negocio en un paquete con tests (más de 850, cobertura del 99 %), los parámetros en ficheros versionados con su fuente, `Decimal` para el dinero, una cadena de auditoría con clave, y una app bilingüe y una API REST sobre el mismo motor.

## El caso completo

La página de Inicio recorre el caso del cliente activo en cuatro pasos, cada uno con su estado, un resumen de su resultado y un enlace a su página. Todo se calcula en el momento a partir de las respuestas y la cartera del cliente:

1. **Idoneidad**: perfil de riesgo a partir del cuestionario, incoherencias en las respuestas y si la evaluación está registrada en el registro de auditoría.
2. **Análisis de cartera**: valor, clase de riesgo orientativa, gastos corrientes, alertas y si la cartera encaja con el perfil.
3. **Plan de migración**: de la cartera actual a una objetivo (escrita por el asesor, o un ejemplo ilustrativo con los fondos que encajan con el cliente): qué se traspasa, qué se vende, cuánto cuesta en impuestos y cuánto evitan los traspasos.
4. **Informes**: un PDF por paso, en el idioma elegido.

La app trae tres clientes ficticios: un inversor conservador cerca de la jubilación con una cartera cara y con solapamientos; un inversor moderado con fondos indexados y un ETF; y un cliente con mucha tolerancia al riesgo pero poca capacidad para soportar pérdidas, cuyas respuestas se contradicen, así que su evaluación queda pendiente de aclarar.

[<img src="docs/images/home.jpg" width="480" alt="Inicio: recorrido del caso completo">](docs/images/home.jpg)

Las capturas están tomadas con la interfaz en inglés; la app se abre en español por defecto.

## Módulos

La documentación técnica de cada módulo está en inglés.

| Módulo | Qué problema resuelve | Página | Captura |
|---|---|---|---|
| **Idoneidad** ([docs](docs/suitability.md)) | MiFID II obliga al asesor a conocer al cliente antes de recomendarle nada. El test da un perfil que nunca supera lo que el cliente puede soportar (el menor entre tolerancia, capacidad para soportar pérdidas y horizonte), detecta respuestas contradictorias y comprueba cada producto frente a su mercado objetivo, la política de la entidad y las preferencias de sostenibilidad del cliente. | Test de idoneidad | [<img src="docs/images/suitability.jpg" width="240" alt="Resultado del test de idoneidad">](docs/images/suitability.jpg) |
| **Auditoría** ([ADR 0003](docs/adr/0003-audit-retention-vs-erasure.md)) | Los registros de cada evaluación deben conservarse y no pueden alterarse. Cada evaluación registrada se encadena con la anterior mediante un HMAC con clave, y la verificación señala cualquier entrada modificada, borrada, reordenada o duplicada. | Auditoría | [<img src="docs/images/audit.jpg" width="240" alt="Registro de auditoría y su verificación">](docs/images/audit.jpg) |
| **Análisis de cartera** ([docs](docs/portfolio.md)) | ¿Encaja la cartera actual del cliente con su perfil y vale lo que cuesta? Rentabilidad y riesgo en varios periodos frente a un índice de referencia compuesto, exposición y posiciones repetidas entre fondos, clase de riesgo orientativa, el efecto de los gastos a largo plazo, si cada fondo los justifica, y alertas. | Análisis de cartera | [<img src="docs/images/portfolio.jpg" width="240" alt="Análisis de cartera">](docs/images/portfolio.jpg) |
| **Simulador de traspasos** ([docs](docs/tax.md)) | En España, traspasar entre fondos que cumplen los requisitos difiere el impuesto sobre la ganancia (Ley 35/2006, art. 94). El simulador compara traspasar con reembolsar y reinvertir a lo largo de los años, antes y después del reembolso final, con la escala progresiva de las rentas del ahorro. | Simulador de traspasos | [<img src="docs/images/transfer_simulator.jpg" width="240" alt="Simulador de traspasos">](docs/images/transfer_simulator.jpg) |
| **Plan de migración** ([docs](docs/tax.md#migration-plan)) | Pasar una cartera real a una objetivo fondo a fondo: qué movimientos pueden ser traspasos (sin impuesto, conservando coste y fechas) y cuáles tienen que ser ventas (ganancia o pérdida por FIFO y su impuesto), con las reglas de pérdidas con recompra y la exclusión de los ETF. | Plan de migración | [<img src="docs/images/migration_plan.jpg" width="240" alt="Plan de migración con su coste fiscal">](docs/images/migration_plan.jpg) |

## Arquitectura

Toda la lógica de negocio está en un paquete de Python, `asesor_core`. La app Streamlit y la API REST son adaptadores finos: validan la entrada, llaman a funciones puras del paquete y presentan el resultado. El paquete devuelve claves de mensaje y parámetros, nunca frases ya redactadas; los adaptadores las traducen al idioma elegido con los catálogos de `core/asesor_core/common/locales/`.

```mermaid
flowchart LR
    adviser([Asesor]) --> app
    client([Otros sistemas]) --> api

    subgraph adapters [Adaptadores]
        app["App Streamlit<br/>app/ (varias páginas, ES/EN)"]
        api["API REST · FastAPI<br/>api/ (/v1, OpenAPI)"]
    end

    subgraph core ["asesor_core (lógica de negocio)"]
        suitability["suitability<br/>perfil · incoherencias · encaje de producto · auditoría"]
        portfolio["portfolio<br/>rentabilidad · riesgo · costes · alertas · encaje"]
        tax["tax<br/>impuesto del ahorro · FIFO · traspasos · plan de migración"]
        common["common<br/>i18n · ISIN · PDF · carga de YAML versionados"]
        walkthrough["walkthrough<br/>el caso completo"]
    end

    app --> core
    api --> core
    core --> config[("config/<br/>reglas y parámetros fiscales versionados")]
    core --> data[("data/examples/<br/>clientes y fondos ficticios")]
    core --> log[("registro de auditoría<br/>JSONL + ancla")]
```

- **Decimal para el dinero.** Los importes en euros son `decimal.Decimal` de la entrada a la salida y solo se redondean al presentarlos; `float` y NumPy se usan solo para simulaciones y gráficos. La API serializa los importes como cadenas decimales ([ADR 0004](docs/adr/0004-api-amounts-as-strings.md)).
- **Datos de fondos detrás de una interfaz.** Los fondos y sus históricos de precios vienen de un `FundDataProvider`; la demo usa un conjunto de datos hecho a mano con históricos sintéticos, y se puede conectar una fuente real sin tocar la lógica.
- **Informes PDF** con fpdf2 (Python puro), a partir de una plantilla con el aviso legal y una fuente incluida para que se vean bien €, ñ y las tildes.

## API REST

El mismo motor se expone como una API REST versionada bajo `/v1`: cuestionario, perfil de riesgo, encaje de producto, registro de una evaluación, verificación del registro de auditoría, análisis de cartera, impuesto de las rentas del ahorro, simulación de traspasos y plan de migración, además de los informes PDF. Los errores siguen el formato *problem details* (RFC 9457), cada respuesta lleva el aviso legal en el idioma pedido (`lang=es|en`) y un test de contrato falla ante cualquier cambio no intencionado en `openapi.json`. Ver [docs/api.md](docs/api.md).

![Documentación interactiva de la API en /docs](docs/images/api_docs.jpg)

## Seguridad y cumplimiento

- **Solo datos ficticios.** No hay datos reales de clientes en ningún sitio. Los ISIN de los fondos son válidos (formato y dígito de control), pero usan el prefijo `AA`, que no es un código de país ni uno de los prefijos ISIN en uso o reservados (ISO 6166:2021 y la lista de ANNA), así que nunca pueden coincidir con un producto real.
- **Seudonimización con HMAC.** Los clientes se identifican con un seudónimo aleatorio. El registro de auditoría guarda el resultado de la evaluación, no las respuestas: estas se sustituyen por un HMAC-SHA256 con clave secreta, porque un hash simple de las respuestas de un cuestionario cerrado se podría revertir probando todas las combinaciones ([ADR 0003](docs/adr/0003-audit-retention-vs-erasure.md)).
- **Cadena de auditoría con ancla.** Cada entrada es un HMAC de su JSON canónico encadenado con la anterior, y un ancla aparte guarda el número y el hash de la última entrada, de modo que también se detecta que se borren las últimas líneas. La clave (`AUDIT_HMAC_KEY`) se lee de `.env` o de los *secrets* del despliegue, nunca del repositorio.
- **Parámetros versionados con su fuente.** Las reglas normativas y los parámetros fiscales están en ficheros YAML en [config/](config), cada uno con su versión, fechas de vigencia, fuente y fecha de última revisión; los parámetros fiscales se organizan por ejercicio. Nada normativo está escrito en el código.
- **Matriz normativa.** Cada regla tiene un identificador (`PRF-01`, `TM-KNW`, `TAX-TRF`, ...) y una fuente; los motivos que se muestran al usuario citan ese identificador, y [docs/regulatory_matrix.md](docs/regulatory_matrix.md) relaciona cada uno con su artículo o directriz (MiFID II, Reglamento Delegado (UE) 2017/565, directrices de ESMA, Ley 35/2006). Un test comprueba que cada regla de los YAML tiene fuente y figura en la matriz.
- **Lo no verificado se marca.** Los puntos de la normativa que no se han podido comprobar en el texto oficial se marcan como `TODO-VERIFY` en el código y en la matriz, en lugar de suponerlos.

## Ingeniería

- Python 3.12, gestionado con [uv](https://docs.astral.sh/uv/); Streamlit, FastAPI, Pydantic v2, Plotly y fpdf2.
- Tests con pytest (unitarios de la lógica y de la API con el `TestClient` de FastAPI), con tests de propiedades en Hypothesis para invariantes como «el perfil nunca supera la capacidad para soportar pérdidas» o «FIFO conserva todas las participaciones».
- Integración continua en cada push: ruff (linter y formato), pyright y los tests, que fallan si la cobertura de `asesor_core` baja del 85 %.

## Decisiones de diseño

Los ADR están en inglés.

- [ADR 0001: flujo integrado y lógica de negocio en un paquete](docs/adr/0001-integrated-flow-and-logic-in-package.md)
- [ADR 0002: código en inglés, interfaz bilingüe](docs/adr/0002-bilingual-ui.md)
- [ADR 0003: registro de auditoría, conservar la evidencia y no las respuestas](docs/adr/0003-audit-retention-vs-erasure.md)
- [ADR 0004: importes de la API en euros como cadenas decimales](docs/adr/0004-api-amounts-as-strings.md)

## Cómo ejecutarlo

Requiere [uv](https://docs.astral.sh/uv/). El registro de auditoría necesita una clave secreta en `AUDIT_HMAC_KEY`: para uso local, copia el fichero de ejemplo, que trae una clave de demostración; en un despliegue, define la variable en los *secrets* de la plataforma.

```powershell
Copy-Item .env.example .env
uv sync
uv run streamlit run app/main.py
```

La app se abre en http://localhost:8501. La API y las comprobaciones:

```powershell
uv run uvicorn api.main:app --reload   # documentación de la API en http://localhost:8000/docs
uv run pytest --cov=asesor_core
uv run ruff check .
uv run pyright
```

### Despliegue

La demo pública funciona en [Streamlit Community Cloud](https://streamlit.io/cloud), que instala las dependencias desde `uv.lock`. Su configuración:

- Repositorio `alexbrks95/suite-asesor`, rama `main`, fichero principal `app/main.py`, Python 3.12.
- *Secrets*: `AUDIT_HMAC_KEY = "..."`, una clave aleatoria de al menos 32 bytes que solo existe en los *secrets* de la plataforma (no la clave de demostración de `.env.example`). Los *secrets* de primer nivel llegan a la app como variables de entorno, que es de donde lee la clave.
- El registro de auditoría se escribe en el disco local de la app: lo comparten todos los visitantes de la demo y se pierde cada vez que la app se reinicia. Un despliegue real lo guardaría en un almacenamiento persistente y con control de acceso.

Community Cloud solo aloja apps de Streamlit, así que la demo pública no incluye la API REST.

## Cómo está hecho

Lo he construido con [Claude Code](https://claude.com/claude-code), sesión a sesión y siguiendo un plan escrito. Cada sesión terminaba en una parada en la que yo pasaba los tests, probaba el cambio a mano y lo revisaba antes de hacer el commit. El plan y el avance están en [PLAN.md](PLAN.md) y [PROGRESS.md](PROGRESS.md).

## Autor

**Alejandro Pazos**: ingeniero de software (.NET, SecDevOps) con experiencia en ciberseguridad, certificado MiFID II en asesoramiento en inversión (UC3M, 2026), en la intersección entre fintech y finanzas.

[LinkedIn](https://www.linkedin.com/in/alejandro-p-0910211b7)

## Licencia

[MIT](LICENSE). Los informes PDF incluyen la fuente Lato, con licencia SIL Open Font License 1.1 ([core/asesor_core/common/fonts/OFL.txt](core/asesor_core/common/fonts/OFL.txt)).
