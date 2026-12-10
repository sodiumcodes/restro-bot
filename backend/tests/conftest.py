"""Root pytest configuration loaded before any test module imports app."""
import os
from pathlib import Path
from dotenv import load_dotenv

# Load backend/.env so TEST_DATABASE_URL is picked up when not exported in the shell.
load_dotenv(Path(__file__).resolve().parents[1] / ".env")

_test_db_url = os.environ.get("TEST_DATABASE_URL")
if _test_db_url:
    # Override DATABASE_URL before app.core.config or app.database.connection is imported.
    os.environ["DATABASE_URL"] = _test_db_url
