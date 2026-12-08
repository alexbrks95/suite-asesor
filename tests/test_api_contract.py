"""Contract test: the OpenAPI document must not change by accident.

`tests/openapi.json` is the published contract. If this test fails after an intended change,
update the snapshot with `uv run python scripts/update_openapi.py` and review its diff; an
incompatible change needs a new version of the API (see docs/api.md).
"""

import json

from scripts.update_openapi import SNAPSHOT, render


def test_openapi_matches_the_snapshot() -> None:
    current = json.loads(render())
    saved = json.loads(SNAPSHOT.read_text(encoding="utf-8"))

    changed = sorted(
        set(current["paths"]) ^ set(saved["paths"])
        | {path for path in current["paths"] if current["paths"][path] != saved["paths"].get(path)}
    )
    assert current == saved, (
        "The OpenAPI contract changed"
        + (f" (paths: {', '.join(changed)})" if changed else "")
        + ". If intended, run: uv run python scripts/update_openapi.py"
    )


def test_every_route_is_versioned_and_documented() -> None:
    spec = json.loads(render())

    for path, operations in spec["paths"].items():
        assert path.startswith("/v1/"), path
        for method, operation in operations.items():
            assert operation.get("summary"), f"{method.upper()} {path} has no summary"
            assert operation.get("description"), f"{method.upper()} {path} has no description"
            assert operation.get("tags"), f"{method.upper()} {path} has no tag"


def test_euro_amounts_are_strings_in_responses() -> None:
    schemas = json.loads(render())["components"]["schemas"]

    assert schemas["SavingsTaxResponse"]["properties"]["tax"]["type"] == "string"
    plan = schemas["MigrationPlan"]["properties"]
    assert plan["total_value"]["type"] == "string"
    assert plan["tax"]["type"] == "string"
