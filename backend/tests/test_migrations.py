"""Static checks on the Alembic revision chain (no database needed)."""
import re
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

ALEMBIC_DIR = Path(__file__).resolve().parents[1] / "alembic"


def _scripts() -> ScriptDirectory:
    config = Config()
    config.set_main_option("script_location", str(ALEMBIC_DIR))
    return ScriptDirectory.from_config(config)


def test_single_base_and_head():
    scripts = _scripts()
    assert len(scripts.get_bases()) == 1
    assert len(scripts.get_heads()) == 1


def test_base_revision_creates_the_tables_later_revisions_alter():
    # A missing initial migration leaves a fresh database impossible to build.
    scripts = _scripts()
    base = scripts.get_revision(scripts.get_bases()[0])
    source = Path(base.path).read_text(encoding="utf-8")
    created = set(re.findall(r"create_table\(\s*['\"](\w+)['\"]", source))
    assert {
        "sessions", "chat_messages", "carts", "menu_items", "menu_embeddings",
        "orders", "order_items", "order_idempotency", "llm_fallback_log",
    } <= created
