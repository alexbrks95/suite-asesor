"""Punto de entrada de la Suite del Asesor (Streamlit, varias páginas).

Solo interfaz: la lógica de negocio vive en `asesor_core`.
Ejecutar con: uv run streamlit run app/Inicio.py
"""

import streamlit as st

from asesor_core import __version__
from asesor_core.comun.aviso import AVISO_LEGAL

st.set_page_config(page_title="Suite del Asesor", page_icon="📊", layout="wide")


def inicio() -> None:
    st.title("Suite del Asesor")
    st.write(
        "Un caso de cliente de principio a fin: **idoneidad MiFID II** → "
        "**análisis de su cartera actual** → **plan de migración** con su coste fiscal."
    )
    st.info("Esqueleto inicial (sesión 0.1). Las páginas se irán completando sesión a sesión.")
    st.caption(f"Versión {__version__}")


paginas = {
    "Suite del Asesor": [st.Page(inicio, title="Inicio", icon="🏠", default=True)],
    "Idoneidad": [
        st.Page("paginas/idoneidad.py", title="Test de idoneidad", icon="🧭"),
        st.Page("paginas/auditoria.py", title="Auditoría", icon="🔒"),
    ],
    "Cartera": [st.Page("paginas/cartera.py", title="Análisis de cartera", icon="📈")],
    "Fiscalidad": [
        st.Page("paginas/simulador_traspasos.py", title="Simulador de traspasos", icon="🔁"),
        st.Page("paginas/plan_migracion.py", title="Plan de migración", icon="🧾"),
    ],
}

navegacion = st.navigation(paginas)

# El aviso se dibuja aquí para que aparezca en todas las páginas.
st.warning(AVISO_LEGAL, icon="⚠️")

navegacion.run()
