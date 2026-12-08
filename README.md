# Suite del Asesor

A tool for financial advisers and investors in Spain that follows a client case from start to finish: **MiFID II suitability assessment**, **analysis of the current portfolio** and a **migration plan** with its tax cost (fund transfers and savings income tax). It ships a Streamlit app — with the interface in Spanish and English — and a REST API on top of the same engine.

> ⚠️ **Demonstration tool. It does not constitute financial or tax advice.** All client and fund data is fictitious.

Work in progress: the working plan is in [PLAN.md](PLAN.md) and its status in [PROGRESS.md](PROGRESS.md) (both in Spanish). Design decisions are recorded in [docs/adr](docs/adr).

Module documentation: [suitability](docs/suitability.md), [portfolio analysis](docs/portfolio.md), [tax](docs/tax.md) and the [REST API](docs/api.md).

The PDF reports embed the Lato font, under the SIL Open Font License 1.1 ([core/asesor_core/common/fonts/OFL.txt](core/asesor_core/common/fonts/OFL.txt)).

## Running locally

Requires [uv](https://docs.astral.sh/uv/).

The audit log needs a secret key in `AUDIT_HMAC_KEY`. For local use, copy the example file, which holds a demo key; in a deployment, set the variable in the platform's secrets instead.

```powershell
Copy-Item .env.example .env
uv sync
uv run pytest --cov=asesor_core
uv run streamlit run app/main.py
uv run uvicorn api.main:app --reload
```
