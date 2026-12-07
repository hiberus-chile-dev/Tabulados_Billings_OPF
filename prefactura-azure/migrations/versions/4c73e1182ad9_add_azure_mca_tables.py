"""add Azure MCA tables

Revision ID: 4c73e1182ad9
Revises: a9f2c51d7b34
Create Date: 2026-12-03

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "4c73e1182ad9"
down_revision: Union[str, Sequence[str], None] = "a9f2c51d7b34"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE_OPTIONS = {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"}


def upgrade() -> None:
    op.create_table(
        "azure_mca_periodo",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("anio", sa.Integer(), nullable=False),
        sa.Column("mes", sa.Integer(), nullable=False),
        sa.Column(
            "pct_cargo",
            sa.Float(precision=53),
            server_default="0.03",
            nullable=False,
        ),
        sa.Column("archivo_origen", sa.String(length=255)),
        sa.Column("hash_archivo", sa.String(length=64)),
        sa.Column(
            "cantidad_filas",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
        sa.Column(
            "fecha_carga",
            sa.DateTime(),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.CheckConstraint("mes BETWEEN 1 AND 12", name="azure_mca_ck_mes"),
        sa.CheckConstraint(
            "pct_cargo >= 0 AND pct_cargo < 1",
            name="azure_mca_ck_pct_cargo",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("anio", "mes", name="azure_mca_uq_periodo"),
        **TABLE_OPTIONS,
    )
    op.create_table(
        "azure_mca_detalle",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("periodo_id", sa.Integer(), nullable=False),
        sa.Column("hoja_origen", sa.String(length=100), nullable=False),
        sa.Column("fila_origen", sa.Integer(), nullable=False),
        sa.Column("periodo_servicio", sa.String(length=100)),
        sa.Column("tipo_transaccion", sa.String(length=150)),
        sa.Column("moneda", sa.String(length=3), nullable=False),
        sa.Column("cargos_creditos_usd", sa.Float(precision=53), nullable=False),
        sa.CheckConstraint("moneda = 'USD'", name="azure_mca_ck_detalle_usd"),
        sa.ForeignKeyConstraint(
            ["periodo_id"],
            ["azure_mca_periodo.id"],
            name="azure_mca_fk_detalle_periodo",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "periodo_id",
            "hoja_origen",
            "fila_origen",
            name="azure_mca_uq_detalle_origen",
        ),
        **TABLE_OPTIONS,
    )

def downgrade() -> None:
    op.drop_table("azure_mca_detalle")
    op.drop_table("azure_mca_periodo")
