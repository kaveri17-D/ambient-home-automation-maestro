"""add_ziva_productivity_tables

Revision ID: d4a8e219c0f1
Revises: ca2f4fc6f2f8
Create Date: 2026-12-02 12:06:30.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "d4a8e219c0f1"
down_revision: str | Sequence[str] | None = "ca2f4fc6f2f8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "ziva_reminders",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("due_at", sa.String(length=64), nullable=True),
        sa.Column("notes", sa.Text(), nullable=False),
        sa.Column("is_completed", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_ziva_reminders_id"), "ziva_reminders", ["id"], unique=False)
    op.create_index(op.f("ix_ziva_reminders_user_id"), "ziva_reminders", ["user_id"], unique=False)

    op.create_table(
        "ziva_alarms",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("label", sa.String(length=120), nullable=False),
        sa.Column("time_of_day", sa.String(length=16), nullable=False),
        sa.Column("days_of_week", sa.JSON(), nullable=False),
        sa.Column("is_enabled", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_ziva_alarms_id"), "ziva_alarms", ["id"], unique=False)
    op.create_index(op.f("ix_ziva_alarms_user_id"), "ziva_alarms", ["user_id"], unique=False)

    op.create_table(
        "ziva_timers",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("label", sa.String(length=120), nullable=False),
        sa.Column("duration_seconds", sa.Integer(), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_ziva_timers_id"), "ziva_timers", ["id"], unique=False)
    op.create_index(op.f("ix_ziva_timers_user_id"), "ziva_timers", ["user_id"], unique=False)

    op.create_table(
        "ziva_tasks",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("priority", sa.String(length=16), nullable=False),
        sa.Column("due_date", sa.String(length=64), nullable=True),
        sa.Column("is_completed", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_ziva_tasks_id"), "ziva_tasks", ["id"], unique=False)
    op.create_index(op.f("ix_ziva_tasks_user_id"), "ziva_tasks", ["user_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_ziva_tasks_user_id"), table_name="ziva_tasks")
    op.drop_index(op.f("ix_ziva_tasks_id"), table_name="ziva_tasks")
    op.drop_table("ziva_tasks")

    op.drop_index(op.f("ix_ziva_timers_user_id"), table_name="ziva_timers")
    op.drop_index(op.f("ix_ziva_timers_id"), table_name="ziva_timers")
    op.drop_table("ziva_timers")

    op.drop_index(op.f("ix_ziva_alarms_user_id"), table_name="ziva_alarms")
    op.drop_index(op.f("ix_ziva_alarms_id"), table_name="ziva_alarms")
    op.drop_table("ziva_alarms")

    op.drop_index(op.f("ix_ziva_reminders_user_id"), table_name="ziva_reminders")
    op.drop_index(op.f("ix_ziva_reminders_id"), table_name="ziva_reminders")
    op.drop_table("ziva_reminders")
