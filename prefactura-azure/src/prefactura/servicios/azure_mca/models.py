from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from prefactura.db.base import Base


TABLE_OPTIONS = {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"}


class McaPeriodo(Base):
    __tablename__ = "azure_mca_periodo"
    __table_args__ = (
        UniqueConstraint("anio", "mes", name="azure_mca_uq_periodo"),
        CheckConstraint("mes BETWEEN 1 AND 12", name="azure_mca_ck_mes"),
        CheckConstraint(
            "pct_cargo >= 0 AND pct_cargo < 1",
            name="azure_mca_ck_pct_cargo",
        ),
        TABLE_OPTIONS,
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    anio: Mapped[int] = mapped_column(Integer, nullable=False)
    mes: Mapped[int] = mapped_column(Integer, nullable=False)
    pct_cargo: Mapped[float] = mapped_column(
        Float(precision=53),
        nullable=False,
        default=0.03,
        server_default="0.03",
    )
    archivo_origen: Mapped[str | None] = mapped_column(String(255))
    hash_archivo: Mapped[str | None] = mapped_column(String(64))
    cantidad_filas: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    fecha_carga: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.current_timestamp(),
    )

    detalles: Mapped[list["McaDetalle"]] = relationship(
        back_populates="periodo",
        cascade="all, delete-orphan",
    )


class McaDetalle(Base):
    __tablename__ = "azure_mca_detalle"
    __table_args__ = (
        UniqueConstraint(
            "periodo_id",
            "hoja_origen",
            "fila_origen",
            name="azure_mca_uq_detalle_origen",
        ),
        CheckConstraint(
            "moneda = 'USD'",
            name="azure_mca_ck_detalle_usd",
        ),
        TABLE_OPTIONS,
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    periodo_id: Mapped[int] = mapped_column(
        ForeignKey(
            "azure_mca_periodo.id",
            ondelete="CASCADE",
            name="azure_mca_fk_detalle_periodo",
        ),
        nullable=False,
    )
    hoja_origen: Mapped[str] = mapped_column(String(100), nullable=False)
    fila_origen: Mapped[int] = mapped_column(Integer, nullable=False)
    periodo_servicio: Mapped[str | None] = mapped_column(String(100))
    tipo_transaccion: Mapped[str | None] = mapped_column(String(150))
    moneda: Mapped[str] = mapped_column(String(3), nullable=False)
    cargos_creditos_usd: Mapped[float] = mapped_column(
        Float(precision=53),
        nullable=False,
    )
    datos_origen: Mapped[dict[str, Any] | None] = mapped_column(JSON)

    periodo: Mapped[McaPeriodo] = relationship(back_populates="detalles")
