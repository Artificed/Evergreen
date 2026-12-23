import json
from pathlib import Path

from evergreen.api.app import app

TARGET = Path(__file__).resolve().parents[2] / "dist" / "openapi.json"


def write_openapi() -> None:
    TARGET.parent.mkdir(exist_ok=True)
    TARGET.write_text(json.dumps(app.openapi(), indent=2) + "\n")


if __name__ == "__main__":
    write_openapi()
