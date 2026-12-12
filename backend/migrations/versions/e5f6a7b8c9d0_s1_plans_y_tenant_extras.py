"""S1: plans table + tenants extras

- Tabla plans (free/pro/business)
- tenants.plan_id FK (NULL = grandfathered/legacy)
- tenants.timezone, currency, locale
- tenants.settings JSONB
- tenants.trial_ends_at

Revision ID: e5f6a7b8c9d0
Revises: 94decd83255f
Create Date: 2026-12-12
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "e5f6a7b8c9d0"
down_revision = "94decd83255f"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "plans",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(50), unique=True, nullable=False, index=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("price", sa.Numeric(10, 2), nullable=False, server_default="0"),
        sa.Column("currency", sa.String(3), nullable=False, server_default="ARS"),
        sa.Column("interval", sa.String(20), nullable=False, server_default="monthly"),
        sa.Column("limits", postgresql.JSONB, nullable=True),
        sa.Column("included_modules", postgresql.JSONB, nullable=True),
        sa.Column("creado_en", sa.DateTime(timezone=True), server_default=sa.text("now()")),
    )

    op.add_column("tenants", sa.Column(
        "plan_id", sa.Integer(),
        sa.ForeignKey("plans.id", ondelete="SET NULL"),
        nullable=True,
    ))
    op.add_column("tenants", sa.Column(
        "timezone", sa.String(50), nullable=False,
        server_default="America/Argentina/Buenos_Aires",
    ))
    op.add_column("tenants", sa.Column(
        "currency", sa.String(3), nullable=False, server_default="ARS",
    ))
    op.add_column("tenants", sa.Column(
        "locale", sa.String(10), nullable=False, server_default="es-AR",
    ))
    op.add_column("tenants", sa.Column("settings", postgresql.JSONB, nullable=True))
    op.add_column("tenants", sa.Column("trial_ends_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("tenants", "trial_ends_at")
    op.drop_column("tenants", "settings")
    op.drop_column("tenants", "locale")
    op.drop_column("tenants", "currency")
    op.drop_column("tenants", "timezone")
    op.drop_column("tenants", "plan_id")
    op.drop_table("plans")
