# Suite del Asesor

Herramienta para asesores e inversores en España que recorre un caso de cliente de principio a fin: **test de idoneidad MiFID II**, **análisis de la cartera actual** y **plan de migración** con su coste fiscal (traspasos e IRPF del ahorro). Incluye una app Streamlit y una API REST sobre el mismo motor.

> ⚠️ **Herramienta de demostración. No constituye asesoramiento financiero ni fiscal.** Todos los datos de clientes y fondos son ficticios.

Proyecto en construcción: el plan de trabajo está en [PLAN.md](PLAN.md) y el estado en [PROGRESS.md](PROGRESS.md).

## Ejecutar en local

Requiere [uv](https://docs.astral.sh/uv/).

```powershell
uv sync
uv run pytest --cov=asesor_core
uv run streamlit run app/Inicio.py
uv run uvicorn api.main:app --reload
```
