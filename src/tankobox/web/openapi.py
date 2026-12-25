"""Prints the OpenAPI schema, which the web app's types are generated from.

The app is built but not started, so no database is opened and nothing is written.
"""

import json
import tempfile
from pathlib import Path

from tankobox.config import Settings
from tankobox.web.app import create_app


def main() -> None:
    with tempfile.TemporaryDirectory() as config_dir:
        app = create_app(Settings(config_dir=Path(config_dir)))
        print(json.dumps(app.openapi(), indent=2))


if __name__ == "__main__":
    main()
