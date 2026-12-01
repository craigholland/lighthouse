"""Run the complete backend suite in the disposable Linux verification image."""

from importlib.metadata import version
import json
import os
from pathlib import Path
import platform
import sys
import tomllib
import unittest

from sqlalchemy import create_engine, text


def main():
    """Require actual Linux/Python/PostgreSQL and fail if any tests are skipped."""
    assert sys.version_info >= (3, 15)
    assert platform.system() == "Linux"
    assert tomllib.loads(Path("pyproject.toml").read_text())["project"]["requires-python"] == ">=3.15"
    configured = os.environ["LIGHTHOUSE_TEST_DATABASE_URL"]
    engine = create_engine(configured, hide_parameters=True)
    try:
        with engine.connect() as connection:
            postgres = connection.scalar(text("SHOW server_version"))
            assert int(connection.scalar(text("SHOW server_version_num"))) // 10000 == 17
    finally:
        engine.dispose()
    result = unittest.TextTestRunner(verbosity=1).run(unittest.defaultTestLoader.discover("tests"))
    receipt = {
        "checked_commit": os.environ["LIGHTHOUSE_CHECKED_COMMIT"],
        "cwd": str(Path.cwd()), "python": sys.version, "platform": platform.platform(),
        "postgresql": postgres,
        "dependencies": {name: version(name) for name in
                         ("pydantic", "fastapi", "uvicorn", "SQLAlchemy", "alembic", "psycopg", "psycopg-binary")},
        "command": "python -W error::ResourceWarning -m tests.verify_linux",
        "tests": result.testsRun, "failures": len(result.failures),
        "errors": len(result.errors), "skipped": len(result.skipped),
    }
    print(json.dumps(receipt, indent=2))
    sys.exit(0 if result.wasSuccessful() and not result.skipped else 1)


if __name__ == "__main__":
    main()
