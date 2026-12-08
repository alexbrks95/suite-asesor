"""Request examples for the interactive documentation, built from the fictitious clients."""

from typing import Any

from fastapi.openapi.models import Example

from asesor_core.common.clients import load_clients
from asesor_core.common.i18n import Language
from asesor_core.suitability.questionnaire import load_questionnaire

_CLIENTS = load_clients()
_VERSION = load_questionnaire().version


def _answers(index: int) -> dict[str, Any]:
    return {
        "questionnaire_version": _VERSION,
        "choices": dict(_CLIENTS[index].suitability_answers or {}),
    }


def _summary(index: int) -> str:
    return _CLIENTS[index].label.get(Language.EN)


ANSWERS: dict[str, Example] = {
    f"case_{index + 1}": {"summary": _summary(index), "value": _answers(index)}
    for index in range(len(_CLIENTS))
}

FIT: dict[str, Example] = {
    "case_1_money_market": {
        "summary": f"{_summary(0)} · a money market fund",
        "value": {"answers": _answers(0), "isin": "ZZFND0000096"},
    },
    "case_1_technology": {
        "summary": f"{_summary(0)} · a technology fund",
        "value": {"answers": _answers(0), "isin": "ZZFND0000120"},
    },
}

ASSESSMENT: dict[str, Example] = {
    f"case_{index + 1}": {
        "summary": _summary(index),
        "value": {"client_id": str(_CLIENTS[index].id), "answers": _answers(index)},
    }
    for index in range(len(_CLIENTS))
}


def _portfolio(index: int) -> dict[str, Any] | None:
    portfolio = _CLIENTS[index].portfolio
    return None if portfolio is None else portfolio.model_dump(mode="json")


def _client(index: int) -> dict[str, Any]:
    """The pseudonym and label of an example client, for a report cover."""
    return {"client_id": str(_CLIENTS[index].id), "client_label": _summary(index)}


PORTFOLIO: dict[str, Example] = {
    "case_1_lots": {
        "summary": f"{_summary(0)} · tax lots and answers",
        "value": {"portfolio": _portfolio(0), "answers": _answers(0)},
    },
    "weights": {
        "summary": "Weights only, 50,000 €",
        "value": {
            "weights": {"ZZFND0000047": "40", "ZZFND0000088": "35", "ZZFND0000104": "25"},
            "total_value": "50000",
        },
    },
}


SAVINGS_TAX: dict[str, Example] = {
    "gain_on_top": {
        "summary": "A 10,000 € gain on top of 3,000 € of other savings income",
        "value": {"base": "10000", "tax_year": 2026, "other_savings_income": "3000"},
    },
}

SIMULATION: dict[str, Example] = {
    "two_switches": {
        "summary": "10,000 € at 7 % for 15 years, 2 changes of fund",
        "value": {
            "initial_capital": "10000",
            "gross_return_pct": "7",
            "ter_pcts": ["0.5", "0.5", "0.5"],
            "years": 15,
            "switches": 2,
            "tax_year": 2026,
            "other_savings_income": "3000",
        },
    },
    "redemption_wins": {
        "summary": "150,000 € at 3 % for 5 years, 4 changes: redeeming leaves more",
        "value": {
            "initial_capital": "150000",
            "gross_return_pct": "3",
            "ter_pcts": ["0.5"] * 5,
            "years": 5,
            "switches": 4,
            "tax_year": 2026,
        },
    },
}

# An illustrative target for case 2: no recommendation, only an example of the mechanics.
_TARGET = {"ZZFND0000047": "50", "ZZFND0000104": "30", "ZZFND0000138": "20"}


def _migration(index: int) -> dict[str, Any]:
    return {
        "portfolio": _portfolio(index),
        "target_weights": _TARGET,
        "tax_year": 2026,
        "other_savings_income": str(_CLIENTS[index].other_savings_income),
    }


MIGRATION: dict[str, Example] = {
    "case_2": {
        "summary": f"{_summary(1)} · illustrative target",
        "value": _migration(1),
    },
}

REPORT_SUITABILITY: dict[str, Example] = {
    f"case_{index + 1}": {
        "summary": _summary(index),
        "value": _client(index) | {"answers": _answers(index)},
    }
    for index in range(len(_CLIENTS))
}

REPORT_PORTFOLIO: dict[str, Example] = {
    f"case_{index + 1}": {
        "summary": _summary(index),
        "value": _client(index) | {"portfolio": _portfolio(index), "answers": _answers(index)},
    }
    for index in range(len(_CLIENTS))
}

REPORT_MIGRATION: dict[str, Example] = {
    "case_2": {
        "summary": f"{_summary(1)} · illustrative target",
        "value": _client(1) | _migration(1),
    },
}
