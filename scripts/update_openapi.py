"""Write the OpenAPI snapshot that the contract test compares the API against.

Run it only when a change to the API contract is intended, and review the diff of
`tests/openapi.json` before committing it:

    uv run python scripts/update_openapi.py
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SNAPSHOT = ROOT / "tests" / "openapi.json"


def render() -> str:
    """The OpenAPI document of the API as stable, indented JSON."""
    sys.path.insert(0, str(ROOT))
    from api.main import app

    return json.dumps(app.openapi(), indent=2, ensure_ascii=False, sort_keys=True) + "\n"


def main() -> None:
    SNAPSHOT.write_text(render(), encoding="utf-8", newline="\n")
    print(f"Wrote {SNAPSHOT.relative_to(ROOT).as_posix()}")


if __name__ == "__main__":
    main()
