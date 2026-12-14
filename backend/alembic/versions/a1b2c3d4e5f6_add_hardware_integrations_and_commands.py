"""Add hardware_integrations, device_commands, and universal device columns.

Revision ID: a1b2c3d4e5f6
Revises: f6a8e219d3e4
Create Date: 2026-12-14 20:16:00.000000
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision: str = "a1b2c3d4e5f6"
down_revision: str | None = "f6a8e219d3e4"
branch_labels: tuple[str, ...] | None = None
depends_on: tuple[str, ...] | None = None


def upgrade() -> None:
    op.create_table(
        "hardware_integrations",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("household_id", sa.Integer(), nullable=True),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("protocol", sa.String(length=40), nullable=False),
        sa.Column("driver_id", sa.String(length=80), nullable=True),
        sa.Column("config_json", sa.JSON(), nullable=False),
        sa.Column("encrypted_secrets", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("health_status", sa.String(length=32), nullable=False),
        sa.Column("last_error", sa.String(length=300), nullable=True),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["household_id"], ["households.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_hardware_integrations_id", "hardware_integrations", ["id"])
    op.create_index("ix_hardware_integrations_user_id", "hardware_integrations", ["user_id"])
    op.create_index("ix_hardware_integrations_household_id", "hardware_integrations", ["household_id"])
    op.create_index("ix_hardware_integrations_protocol", "hardware_integrations", ["protocol"])

    op.create_table(
        "device_commands",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("command_uuid", sa.String(length=64), nullable=False),
        sa.Column("idempotency_key", sa.String(length=100), nullable=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("household_id", sa.Integer(), nullable=True),
        sa.Column("device_id", sa.Integer(), nullable=False),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("params_json", sa.JSON(), nullable=False),
        sa.Column("authorization_result", sa.String(length=40), nullable=False),
        sa.Column("status", sa.String(length=40), nullable=False),
        sa.Column("acknowledged", sa.Boolean(), nullable=False),
        sa.Column("failure_reason", sa.String(length=300), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("correlation_id", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["device_id"], ["devices.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["household_id"], ["households.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("command_uuid"),
    )
    op.create_index("ix_device_commands_id", "device_commands", ["id"])
    op.create_index("ix_device_commands_command_uuid", "device_commands", ["command_uuid"])
    op.create_index("ix_device_commands_idempotency_key", "device_commands", ["idempotency_key"])
    op.create_index("ix_device_commands_user_id", "device_commands", ["user_id"])
    op.create_index("ix_device_commands_household_id", "device_commands", ["household_id"])
    op.create_index("ix_device_commands_device_id", "device_commands", ["device_id"])
    op.create_index("ix_device_commands_status", "device_commands", ["status"])
    op.create_index("ix_device_commands_created_at", "device_commands", ["created_at"])

    with op.batch_alter_table("devices") as batch_op:
        batch_op.add_column(sa.Column("integration_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("native_device_id", sa.String(length=160), nullable=True))
        batch_op.add_column(sa.Column("manufacturer", sa.String(length=80), nullable=False, server_default="Ziva"))
        batch_op.add_column(sa.Column("model", sa.String(length=80), nullable=False, server_default="Virtual"))
        batch_op.add_column(sa.Column("firmware_version", sa.String(length=40), nullable=False, server_default="1.0.0"))
        batch_op.add_column(sa.Column("capabilities", sa.JSON(), nullable=False, server_default="[]"))
        batch_op.add_column(sa.Column("supported_commands", sa.JSON(), nullable=False, server_default="[]"))
        batch_op.add_column(sa.Column("health_status", sa.String(length=32), nullable=False, server_default="healthy"))
        batch_op.add_column(sa.Column("metadata_json", sa.JSON(), nullable=False, server_default="{}"))


def downgrade() -> None:
    with op.batch_alter_table("devices") as batch_op:
        batch_op.drop_column("metadata_json")
        batch_op.drop_column("health_status")
        batch_op.drop_column("supported_commands")
        batch_op.drop_column("capabilities")
        batch_op.drop_column("firmware_version")
        batch_op.drop_column("model")
        batch_op.drop_column("manufacturer")
        batch_op.drop_column("native_device_id")
        batch_op.drop_column("integration_id")

    op.drop_table("device_commands")
    op.drop_table("hardware_integrations")
