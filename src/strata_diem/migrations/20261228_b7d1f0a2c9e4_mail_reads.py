"""what a model read out of mail

Revision ID: b7d1f0a2c9e4
Revises: 454bfa0f4807
Create Date: 2026-12-28 09:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b7d1f0a2c9e4"
down_revision: str | Sequence[str] | None = "454bfa0f4807"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "mail_reads",
        sa.Column("key", sa.String(length=100), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column("subject", sa.String(length=300), nullable=False),
        sa.Column("sender", sa.String(length=300), nullable=False),
        sa.Column("link", sa.Text(), nullable=True),
        sa.Column("events", sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint("key", name=op.f("pk_mail_reads")),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("mail_reads")
