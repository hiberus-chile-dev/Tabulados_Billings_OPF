"""add Huawei Telefónica Chile tables

Revision ID: a9f2c51d7b34
Revises: fb8a968c16bc
Create Date: 2026-11-27

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a9f2c51d7b34"
down_revision: Union[str, Sequence[str], None] = "fb8a968c16bc"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE_OPTIONS = {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"}


def upgrade() -> None:
    op.create_table(
        "huawei-tfc-billing_period",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("period", sa.CHAR(length=7), nullable=False),
        sa.Column("period_date", sa.Date(), nullable=False),
        sa.Column("period_year", sa.Integer(), nullable=False),
        sa.Column("period_month", sa.Integer(), nullable=False),
        sa.Column(
            "source",
            sa.Enum("DETAIL", "HISTORICAL", name="huawei_tfc_period_source"),
            nullable=False,
        ),
        sa.Column("default_margin_pct", sa.Numeric(precision=6, scale=4)),
        sa.Column("margin_overrides", sa.JSON()),
        sa.Column("source_filename", sa.String(length=255)),
        sa.Column("file_sha256", sa.CHAR(length=64)),
        sa.Column("row_count", sa.Integer()),
        sa.Column(
            "loaded_at",
            sa.DateTime(),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "period_month BETWEEN 1 AND 12",
            name="huawei_tfc_ck_period_month",
        ),
        sa.CheckConstraint(
            "default_margin_pct IS NULL OR "
            "(default_margin_pct >= 0 AND default_margin_pct < 1)",
            name="huawei_tfc_ck_default_margin",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("period", name="huawei_tfc_uq_period"),
        **TABLE_OPTIONS,
    )
    op.create_index(
        "huawei_tfc_ix_year",
        "huawei-tfc-billing_period",
        ["period_year"],
        unique=False,
    )
    op.create_table(
        "huawei-tfc-bill_detail",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("period_id", sa.Integer(), nullable=False),
        sa.Column("row_number", sa.Integer(), nullable=False),
        sa.Column("customer_id", sa.String(length=64), nullable=False),
        sa.Column(
            "account_name",
            sa.String(length=150, collation="utf8mb4_bin"),
            nullable=False,
        ),
        sa.Column("partner_account_name", sa.String(length=150)),
        sa.Column("product_type", sa.String(length=150)),
        sa.Column("product_name", sa.String(length=255)),
        sa.Column("product_id", sa.String(length=100)),
        sa.Column("billing_item", sa.String(length=100)),
        sa.Column("region", sa.String(length=100)),
        sa.Column("unit_price", sa.Numeric(precision=28, scale=10)),
        sa.Column("usage_amount", sa.Numeric(precision=30, scale=10)),
        sa.Column("usage_unit", sa.String(length=50)),
        sa.Column(
            "customer_expenditure_usd",
            sa.Numeric(precision=28, scale=10),
            nullable=False,
        ),
        sa.Column(
            "coupons_used_usd",
            sa.Numeric(precision=28, scale=10),
            nullable=False,
        ),
        sa.Column(
            "amount_after_coupons_usd",
            sa.Numeric(precision=28, scale=10),
            nullable=False,
        ),
        sa.Column("settlement_type", sa.String(length=50)),
        sa.Column("settlement_discount_pct", sa.Numeric(precision=6, scale=4)),
        sa.Column(
            "pretax_amount_usd",
            sa.Numeric(precision=28, scale=10),
            nullable=False,
        ),
        sa.Column("tax_amount_usd", sa.Numeric(precision=28, scale=10), nullable=False),
        sa.Column("amount_due_usd", sa.Numeric(precision=28, scale=10), nullable=False),
        sa.Column(
            "margin_pct_applied",
            sa.Numeric(precision=6, scale=4),
            nullable=False,
        ),
        sa.Column("ingreso_usd", sa.Numeric(precision=28, scale=10), nullable=False),
        sa.Column("start_time_raw", sa.String(length=40)),
        sa.Column("end_time_raw", sa.String(length=40)),
        sa.Column("extra_json", sa.JSON()),
        sa.ForeignKeyConstraint(
            ["period_id"],
            ["huawei-tfc-billing_period.id"],
            name="huawei_tfc_fk_bd_period",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        **TABLE_OPTIONS,
    )
    op.create_index(
        "huawei_tfc_ix_bd_acc",
        "huawei-tfc-bill_detail",
        ["period_id", "account_name"],
        unique=False,
    )
    op.create_index(
        "huawei_tfc_ix_bd_prod",
        "huawei-tfc-bill_detail",
        ["period_id", "product_type"],
        unique=False,
    )
    op.create_table(
        "huawei-tfc-period_account_summary",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("period_id", sa.Integer(), nullable=False),
        sa.Column(
            "account_name",
            sa.String(length=150, collation="utf8mb4_bin"),
            nullable=False,
        ),
        sa.Column("customer_id", sa.String(length=64)),
        sa.Column("ingreso_usd", sa.Numeric(precision=28, scale=10), nullable=False),
        sa.Column("costo_usd", sa.Numeric(precision=28, scale=10), nullable=False),
        sa.Column("margin_pct_applied", sa.Numeric(precision=6, scale=4)),
        sa.Column("row_count", sa.Integer()),
        sa.CheckConstraint(
            "margin_pct_applied IS NULL OR "
            "(margin_pct_applied >= 0 AND margin_pct_applied < 1)",
            name="huawei_tfc_ck_pas_margin",
        ),
        sa.ForeignKeyConstraint(
            ["period_id"],
            ["huawei-tfc-billing_period.id"],
            name="huawei_tfc_fk_pas_period",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "period_id",
            "account_name",
            name="huawei_tfc_uq_pas",
        ),
        **TABLE_OPTIONS,
    )
    op.create_table(
        "huawei-tfc-period_summary",
        sa.Column("period_id", sa.Integer(), nullable=False),
        sa.Column("ingresos_usd", sa.Numeric(precision=28, scale=10), nullable=False),
        sa.Column("costos_usd", sa.Numeric(precision=28, scale=10), nullable=False),
        sa.Column("margen", sa.Numeric(precision=14, scale=10)),
        sa.Column("account_count", sa.Integer()),
        sa.Column(
            "calculated_at",
            sa.DateTime(),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["period_id"],
            ["huawei-tfc-billing_period.id"],
            name="huawei_tfc_fk_ps_period",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("period_id"),
        **TABLE_OPTIONS,
    )


def downgrade() -> None:
    op.drop_table("huawei-tfc-period_summary")
    op.drop_table("huawei-tfc-period_account_summary")
    op.drop_index("huawei_tfc_ix_bd_prod", table_name="huawei-tfc-bill_detail")
    op.drop_index("huawei_tfc_ix_bd_acc", table_name="huawei-tfc-bill_detail")
    op.drop_table("huawei-tfc-bill_detail")
    op.drop_index("huawei_tfc_ix_year", table_name="huawei-tfc-billing_period")
    op.drop_table("huawei-tfc-billing_period")
