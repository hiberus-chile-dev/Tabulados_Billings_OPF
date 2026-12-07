"""add original MCA dataset to detail rows

Revision ID: 91be6a2d4f70
Revises: 4c73e1182ad9
Create Date: 2026-12-07

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "91be6a2d4f70"
down_revision: Union[str, Sequence[str], None] = "4c73e1182ad9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "azure_mca_detalle",
        sa.Column("datos_origen", sa.JSON(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("azure_mca_detalle", "datos_origen")
