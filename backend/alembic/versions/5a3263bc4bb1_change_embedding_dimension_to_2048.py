"""Change menu embedding dimension to 2048.

Revision ID: b2179f80f306
Revises: 4f2a9c1d7e30
"""

from typing import Sequence, Union

from alembic import op


revision: str = "b2179f80f306"
down_revision: Union[str, Sequence[str], None] = "4f2a9c1d7e30"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade embedding vectors from 384 to 2048 dimensions."""

    # 1. Remove the old HNSW index.
    op.drop_index(
        "ix_menu_embeddings_hnsw",
        table_name="menu_embeddings",
    )

    # 2. Old 384-dimensional vectors cannot be reused.
    # They must be regenerated using the new embedding model.
    op.execute("DELETE FROM menu_embeddings")

    # 3. Change the PostgreSQL vector column dimension.
    op.execute("""
        ALTER TABLE menu_embeddings
        ALTER COLUMN embedding TYPE vector(2048)
        USING embedding::vector(2048)
    """)

    # 4. Recreate HNSW using half-precision indexing.
    op.execute("""
        CREATE INDEX ix_menu_embeddings_hnsw
        ON menu_embeddings
        USING hnsw (
            (embedding::halfvec(2048)) halfvec_cosine_ops
        )
    """)


def downgrade() -> None:
    """Restore the original 384-dimensional vector schema."""

    # Remove the 2048-dimensional index.
    op.drop_index(
        "ix_menu_embeddings_hnsw",
        table_name="menu_embeddings",
    )

    # 2048-dimensional embeddings cannot be reused as 384-dimensional
    # embeddings. They must be regenerated if we downgrade.
    op.execute("DELETE FROM menu_embeddings")

    # Restore the original column dimension.
    op.execute("""
        ALTER TABLE menu_embeddings
        ALTER COLUMN embedding TYPE vector(384)
        USING embedding::vector(384)
    """)

    # Restore the original HNSW index.
    op.execute("""
        CREATE INDEX ix_menu_embeddings_hnsw
        ON menu_embeddings
        USING hnsw (embedding vector_cosine_ops)
    """)
