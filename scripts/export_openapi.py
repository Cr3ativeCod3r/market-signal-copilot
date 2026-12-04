"""Write the API's OpenAPI document to frontend/openapi.json.

The web app's types are generated from this file (`npm run api:types`),
and CI checks that it matches the code and that a change to it is not
breaking for existing clients (oasdiff).

    cd backend
    uv run python ../scripts/export_openapi.py          # write
    uv run python ../scripts/export_openapi.py --check  # fail if stale
"""

import argparse
import json
import sys
from pathlib import Path

from copilot.api.app import create_app
from copilot.infra.settings import Settings

OUT = Path(__file__).resolve().parents[1] / "frontend" / "openapi.json"


def render() -> str:
    # Building the app touches no network: engine, Redis and LLM clients are lazy.
    app = create_app(Settings(_env_file=None))  # type: ignore[call-arg]
    return json.dumps(app.openapi(), indent=2, sort_keys=True) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--check", action="store_true", help="exit 1 if the file is stale")
    args = parser.parse_args()
    spec = render()
    if args.check:
        if not OUT.exists() or OUT.read_text() != spec:
            sys.exit("frontend/openapi.json is stale: run scripts/export_openapi.py")
        return
    OUT.write_text(spec)
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
