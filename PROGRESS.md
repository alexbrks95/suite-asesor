# PROGRESS.md

## Hecho
- Revisión y refinamiento del plan antes de empezar (PLAN.md, CLAUDE.md y PROGRESS.md reescritos).
- Sesión 0.1: repositorio git en `main`, `pyproject.toml` con uv (Python 3.12), paquete `asesor_core` con sus subpaquetes vacíos, app Streamlit de varias páginas con el aviso legal, API FastAPI con un endpoint de salud, tests, ruff, pyright y CI en GitHub Actions.
- Sesión 0.2:
  - Cambio de convención de idiomas: código, comentarios, tests y documentación del repo en inglés; lo que se ve en el navegador, bilingüe. Se renombró lo hecho en la 0.1 (`common`, `suitability`, `portfolio`, `tax`; `app/main.py` + `app/views/`; `GET /v1/health`).
  - i18n (`common/i18n.py` + `locales/es.yaml`, `en.yaml`), selector de idioma en la app, parámetro `lang` en la API.
  - Validador y generador de ISIN ficticios (`common/isin.py`), carga de YAML versionados (`common/config.py`), 3 clientes ficticios con textos en es/en (`data/examples/clients.yaml`, `common/clients.py`).
  - ADR 0000 (plantilla), 0001 (flujo integrado) y 0002 (interfaz bilingüe); esqueleto de `docs/regulatory_matrix.md`. 73 tests.
- Sesión 1.1: cuestionario de idoneidad configurable (`config/suitability_v1.yaml`: 4 bloques, 21 preguntas en es/en, 13 reglas con id y fuente), modelos y validación interna del cuestionario (`suitability/questionnaire.py`), cálculo del perfil, detección de incoherencias y evaluación (`suitability/profile.py`), respuestas de los 3 clientes ficticios, textos de perfil en los catálogos y matriz normativa rellena con test de completitud. 151 tests (incluidas 2 propiedades con hypothesis).

- Sesión 1.2: productos con su mercado objetivo (`suitability/products.py`, 11 productos ficticios en `data/examples/products.yaml`), reglas de encaje versionadas (`config/product_fit_v1.yaml`: 13 reglas, tablas de horizonte y SRI máximo) y `assess_fit` con 4 resultados y comprobaciones trazables (`suitability/fit.py`). El perfil guarda ahora el objetivo del cliente. Matriz normativa ampliada. 211 tests.

- Sesión 1.3: registro de auditoría encadenado (`suitability/audit.py`): JSONL de solo añadir con JSON canónico, HMAC-SHA256 de las respuestas y de la cadena (subclaves separadas), ancla, `verify_chain` con 9 tipos de problema y `verify_answers`. Textos de verificación en los catálogos, ADR 0003 y requisitos de conservación en la matriz. 248 tests.

- Sesión 1.4: páginas de Idoneidad (cuestionario por bloques con barra de progreso, aviso de incoherencias, perfil explicado por dimensión, encaje con los 11 productos con los motivos y el id de cada regla, botón para registrar la evaluación) y Auditoría (lista de evaluaciones y "Verificar integridad"). Selector de cliente en la barra lateral (los 3 de ejemplo o uno nuevo en blanco) y exportación e importación del caso en JSON (`asesor_core/case.py`). `app/state.py` con acceso tipado al estado. 259 tests.

## Pendiente
- Sesión 1.5
- Añadir la cartera al estado compartido (`app/state.py`) y al fichero del caso cuando exista su modelo (sesión 2.1).
- TODO-VERIFY: que el prefijo ficticio `ZZ` no lo use ninguna agencia de codificación (ANNA) para emitir ISIN.
- TODO-VERIFY: correspondencia de los campos del mercado objetivo con el European MiFID Template (EMT), si algún día se conecta una fuente real.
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
- **Perfil (PRF-01)**: el perfil final es el mínimo de **tres** niveles —tolerancia, capacidad de soportar pérdidas y horizonte—, no solo de los dos que decía el plan: con un horizonte de menos de un año no tiene sentido un perfil alto. Se guarda qué dimensiones limitan el perfil (`limiting_dimensions`) para explicarlo en la interfaz.
- Los conocimientos (nivel 1–3) no limitan el perfil: solo abren o cierran los productos complejos (KNW-01, que además exige declarar que se entienden).
- Escalas: perfil 1–5 (Conservador, Moderado, Equilibrado, Dinámico, Agresivo); cada dimensión suma puntos y una tabla de tramos en el YAML los convierte en nivel.
- Las preguntas de detalle de sostenibilidad son condicionales (`only_if`): solo se exigen si el cliente dice tener preferencias; si no, se ignoran.
- Las incoherencias son reglas "todas estas condiciones a la vez" definidas en el YAML. Con cualquier incoherencia, la evaluación queda **pendiente de aclarar**, pero el perfil se calcula igualmente.
- Los textos visibles de las reglas (descripciones y mensajes) están en el propio YAML como `{es, en}`; la lógica solo devuelve ids de regla.
- Las reglas que son decisión de diseño de la herramienta y no exigencia literal de la norma se marcan como "Internal policy (demo)".
- Fuentes de idoneidad verificadas el 2026-12-07 contra EUR-Lex (Directiva 2014/65/UE art. 25(2); Reglamento Delegado 2017/565 arts. 2(7), 54 y 55, con la modificación del 2021/1253) y ESMA35-43-3172. Base directa de las reglas INC: art. 54(7)(d) del 2017/565 y directriz general 4, párrafos 49 y 51.
- **Sin autoevaluación** (ESMA35-43-3172, párr. 46–48): los conocimientos se miden con 3 preguntas tipo test con una respuesta correcta y opción "No lo sé" (diversificación, bonos y tipos, apalancamiento), en lugar de preguntar qué productos entiende el cliente. KNW-01 exige acertar la de apalancamiento. La tolerancia usa la elección entre 3 carteras con ganancias y pérdidas en euros, no una frase sobre la actitud ante el riesgo.
- PIA en dos preguntas (clima y medio ambiente; asuntos sociales, laborales, derechos humanos y corrupción), según los dos grupos de indicadores obligatorios del Reglamento Delegado 2022/1288, anexo I, cuadro 1 (párr. 26 de ESMA). No se piden criterios cuantitativos por indicador: queda como posible mejora.
- INC-07: el ejemplo de contradicción del párr. 51 de ESMA (sin experiencia y actitud agresiva).
- **Encaje con 4 resultados**: adecuado / adecuado solo si el cliente adapta sus preferencias de sostenibilidad (ESMA35-43-3172, párr. 81–82: la sostenibilidad se mira en un segundo paso) / no adecuado / pendiente (con incoherencias sin aclarar no se concluye sobre ningún producto).
- **Dos capas de control**: el mercado objetivo que define el fabricante (TM-*, las cinco categorías de ESMA35-43-3448, párr. 19, en las escalas de la herramienta) y la política de la entidad (POL-SRI, tabla perfil → SRI máximo; POL-CPX, productos complejos con KNW-01).
- **Sostenibilidad**: el producto debe cumplir todas las preferencias que fija el cliente (política interna). Un cliente sin preferencias es "neutral" y no tiene comprobaciones de sostenibilidad (párr. 85).
- Cada producto se evalúa solo; la excepción por diversificación con enfoque de cartera (ESMA35-43-3448, párr. 62) se deja para el análisis de cartera (módulo 2).
- `assess_fit` devuelve todas las comprobaciones (también las superadas) con el id de la regla y los valores comparados; `fit_message` traduce las fallidas. Tipo de cliente por defecto: minorista.
- **Periodo recomendado de los fondos de renta variable de ejemplo: 5 años** (antes 7, demasiado conservador). Es lo que indican los KID reales de fondos indexados de RV global (Fidelity MSCI World, iShares Developed World, Amundi; comprobado el 2026-12-07). El horizonte del cliente se sigue comparando con el **mínimo** de su tramo ("3–5 años" cuenta como 3): con 3–5 años, la renta variable entra a través de los mixtos o de una parte de la cartera (excepción por diversificación, módulo 2), no como fondo 100 % de RV.
- Los productos de ejemplo usan ISIN ficticios `ZZPRD…`; el modelo rechaza cualquier ISIN que no sea ficticio.
- **Auditoría** (ADR 0003): la cadena también es un HMAC con clave, no un SHA-256 simple; si no, cualquiera con acceso al fichero podría editar una entrada y recalcular todos los hashes y el ancla. De `AUDIT_HMAC_KEY` (mínimo 32 bytes) se derivan dos subclaves: respuestas y cadena. El HMAC de las respuestas incluye el seudónimo y la versión, para que dos clientes con las mismas respuestas no compartan valor.
- La verificación calcula el HMAC sobre cada línea tal como está escrita, no sobre el modelo vuelto a serializar, para que los cambios futuros en los modelos no invaliden entradas antiguas.
- **Plazo de conservación** (verificado el 2026-12-07): 5 años desde que se genera el registro, hasta 7 si lo pide la CNMV (Ley 6/2023, art. 177.3; RD 813/2023, art. 90.8). El cómputo desde el fin de la relación es de la normativa de blanqueo, no de MiFID; el contrato con el cliente se conserva al menos mientras dure la relación (2017/565, art. 73).
- **Registrar una evaluación es un acto explícito** (botón), no algo automático al ver el resultado: así cada recarga de la página no añade entradas al registro. Se registra también una evaluación pendiente de aclarar, porque es evidencia de lo que se evaluó.
- **El fichero del caso** guarda el seudónimo y las respuestas (pueden estar incompletas), nunca el resultado: al importarlo se vuelve a calcular, para que un fichero editado a mano no pueda imponer un perfil. Se rechaza si es de otra versión del cuestionario.
- La clave `AUDIT_HMAC_KEY` se lee de `.env` con python-dotenv; las variables de entorno reales (secrets del despliegue) tienen prioridad. Sin clave, la app avisa y no registra ni verifica.
- Streamlit: las respuestas viven en un diccionario propio del estado, no solo en los widgets (Streamlit borra el estado de los widgets que no se dibujan). Al cambiar de cliente, los widgets de respuesta y el selector de cliente reciben claves nuevas: si no, el navegador reenvía los valores antiguos con el siguiente clic y pisan las respuestas del cliente nuevo (se vio al probar con el caso 3). El selector de cliente tiene una clave por idioma para que el nombre del cliente elegido se traduzca.
- Escribir con el registro y el ancla en desacuerdo está prohibido (`AuditError`): primero hay que verificar. Los registros generados van a `var/audit/` (ignorado por git).
