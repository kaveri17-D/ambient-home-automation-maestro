"""add_google_oauth_identities

Revision ID: e5f7a318b9c2
Revises: d4a8e219c0f1
Create Date: 2026-12-11 21:35:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "e5f7a318b9c2"
down_revision: str | Sequence[str] | None = "d4a8e219c0f1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch_op:
        batch_op.alter_column(
            "hashed_password",
            existing_type=sa.String(length=255),
            nullable=True,
        )

    op.create_table(
        "user_oauth_identities",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("provider_subject", sa.String(length=255), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("email_verified", sa.Boolean(), nullable=False),
        sa.Column("avatar_url", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("provider", "provider_subject", name="uq_oauth_provider_subject"),
        sa.UniqueConstraint("user_id", "provider", name="uq_oauth_user_provider"),
    )
    op.create_index("ix_user_oauth_identities_id", "user_oauth_identities", ["id"], unique=False)
    op.create_index(
        "ix_user_oauth_identities_user_id", "user_oauth_identities", ["user_id"], unique=False
    )
    op.create_index(
        "ix_user_oauth_identities_provider", "user_oauth_identities", ["provider"], unique=False
    )
    op.create_index(
        "ix_user_oauth_identities_email", "user_oauth_identities", ["email"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_user_oauth_identities_email", table_name="user_oauth_identities")
    op.drop_index("ix_user_oauth_identities_provider", table_name="user_oauth_identities")
    op.drop_index("ix_user_oauth_identities_user_id", table_name="user_oauth_identities")
    op.drop_index("ix_user_oauth_identities_id", table_name="user_oauth_identities")
    op.drop_table("user_oauth_identities")

    with op.batch_alter_table("users") as batch_op:
        batch_op.alter_column(
            "hashed_password",
            existing_type=sa.String(length=255),
            nullable=False,
        )
