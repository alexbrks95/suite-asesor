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

PORTFOLIO: dict[str, Example] = {
    "case_1_lots": {
        "summary": f"{_summary(0)} · tax lots and answers",
        "value": {
            "portfolio": (
                _CLIENTS[0].portfolio.model_dump(mode="json") if _CLIENTS[0].portfolio else None
            ),
            "answers": _answers(0),
        },
    },
    "weights": {
        "summary": "Weights only, 50,000 €",
        "value": {
            "weights": {"ZZFND0000047": "40", "ZZFND0000088": "35", "ZZFND0000104": "25"},
            "total_value": "50000",
        },
    },
}
