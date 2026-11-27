from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from prefactura.db.base import Base
from prefactura.servicios.azure_pf.ingesta.esquema import (
    COLUMNAS_ORIGEN,
    DATE_FIELDS,
    DECIMAL_FIELDS,
    DECIMAL_PRECISIONS,
    INTEGER_FIELDS,
    STRING_LENGTHS,
    TEXT_FIELDS,
)


class Proyecto(Base):
    __tablename__ = "azure_pf_proyecto"
    id: Mapped[int] = mapped_column(primary_key=True)
    codigo: Mapped[str] = mapped_column(String(80), unique=True)
    nombre: Mapped[str] = mapped_column(String(200))
    periodos: Mapped[list["Periodo"]] = relationship(back_populates="proyecto", cascade="all, delete-orphan")


class Periodo(Base):
    __tablename__ = "azure_pf_periodo"
    __table_args__ = (
        UniqueConstraint("proyecto_id", "anio", "mes"),
        CheckConstraint("mes BETWEEN 1 AND 12"),
        CheckConstraint("pct_ganancia >= 0 AND pct_ganancia < 1"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    proyecto_id: Mapped[int] = mapped_column(ForeignKey("azure_pf_proyecto.id", ondelete="CASCADE"))
    anio: Mapped[int] = mapped_column(Integer)
    mes: Mapped[int] = mapped_column(Integer)
    pct_ganancia: Mapped[Decimal] = mapped_column(Numeric(8, 4), default=Decimal("0.0720"))
    archivo_origen: Mapped[str | None] = mapped_column(String(255))
    hash_archivo: Mapped[str | None] = mapped_column(String(64))
    fecha_carga: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    proyecto: Mapped[Proyecto] = relationship(back_populates="periodos")
    lineas: Mapped[list["LineaPrefactura"]] = relationship(back_populates="periodo", cascade="all, delete-orphan")
    exclusiones: Mapped[list["ReglaExclusion"]] = relationship(back_populates="periodo", cascade="all, delete-orphan")


class Cliente(Base):
    __tablename__ = "azure_pf_cliente"
    __table_args__ = (UniqueConstraint("proyecto_id", "customer_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    proyecto_id: Mapped[int] = mapped_column(ForeignKey("azure_pf_proyecto.id", ondelete="CASCADE"))
    customer_id: Mapped[str] = mapped_column(String(STRING_LENGTHS["customer_id"]))
    nombre: Mapped[str] = mapped_column(String(STRING_LENGTHS["customer_name"]))


class ReglaExclusion(Base):
    __tablename__ = "azure_pf_regla_exclusion"
    id: Mapped[int] = mapped_column(primary_key=True)
    periodo_id: Mapped[int] = mapped_column(ForeignKey("azure_pf_periodo.id", ondelete="CASCADE"))
    customer_id: Mapped[str] = mapped_column(String(STRING_LENGTHS["customer_id"]))
    activa: Mapped[bool] = mapped_column(Boolean, default=True)
    periodo: Mapped[Periodo] = relationship(back_populates="exclusiones")


class LineaPrefactura(Base):
    __tablename__ = "azure_pf_linea_prefactura"
    id: Mapped[int] = mapped_column(primary_key=True)
    periodo_id: Mapped[int] = mapped_column(ForeignKey("azure_pf_periodo.id", ondelete="CASCADE"))
    cliente_id: Mapped[int] = mapped_column(ForeignKey("azure_pf_cliente.id"))
    fila_origen: Mapped[int] = mapped_column(Integer)
    customer_id: Mapped[str] = mapped_column(String(STRING_LENGTHS["customer_id"]))
    customer_name: Mapped[str] = mapped_column(String(STRING_LENGTHS["customer_name"]))
    periodo: Mapped[Periodo] = relationship(back_populates="lineas")


for _, _, attribute in COLUMNAS_ORIGEN:
    if attribute in {"customer_id", "customer_name"}:
        continue
    if attribute in INTEGER_FIELDS:
        column_type = BigInteger()
    elif attribute in DATE_FIELDS:
        column_type = Date()
    elif attribute in DECIMAL_FIELDS:
        column_type = Numeric(*DECIMAL_PRECISIONS[attribute])
    elif attribute in TEXT_FIELDS:
        column_type = Text()
    elif attribute in STRING_LENGTHS:
        column_type = String(STRING_LENGTHS[attribute])
    else:
        raise ValueError(f"No hay tipo de base de datos configurado para {attribute}")
    setattr(
        LineaPrefactura,
        attribute,
        mapped_column(column_type, nullable=attribute not in {"quantity", "subtotal", "tax_total", "total"}),
    )
