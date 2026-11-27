from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CHAR,
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class HuaweiBase(DeclarativeBase):
    pass


TABLE_OPTIONS = {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"}


class HuaweiBillingPeriod(HuaweiBase):
    __tablename__ = "huawei-tfc-billing_period"
    __table_args__ = (
        UniqueConstraint("period", name="huawei_tfc_uq_period"),
        CheckConstraint(
            "period_month BETWEEN 1 AND 12",
            name="huawei_tfc_ck_period_month",
        ),
        CheckConstraint(
            "default_margin_pct IS NULL OR "
            "(default_margin_pct >= 0 AND default_margin_pct < 1)",
            name="huawei_tfc_ck_default_margin",
        ),
        Index("huawei_tfc_ix_year", "period_year"),
        TABLE_OPTIONS,
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    period: Mapped[str] = mapped_column(CHAR(7), nullable=False)
    period_date: Mapped[date] = mapped_column(Date, nullable=False)
    period_year: Mapped[int] = mapped_column(Integer, nullable=False)
    period_month: Mapped[int] = mapped_column(Integer, nullable=False)
    source: Mapped[str] = mapped_column(
        Enum("DETAIL", "HISTORICAL", name="huawei_tfc_period_source"),
        nullable=False,
    )
    default_margin_pct: Mapped[Decimal | None] = mapped_column(Numeric(6, 4))
    margin_overrides: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    source_filename: Mapped[str | None] = mapped_column(String(255))
    file_sha256: Mapped[str | None] = mapped_column(CHAR(64))
    row_count: Mapped[int | None] = mapped_column(Integer)
    loaded_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.current_timestamp(),
    )

    details: Mapped[list["HuaweiBillDetail"]] = relationship(
        back_populates="period_record",
        cascade="all, delete-orphan",
    )
    account_summaries: Mapped[list["HuaweiPeriodAccountSummary"]] = relationship(
        back_populates="period_record",
        cascade="all, delete-orphan",
    )
    summary: Mapped["HuaweiPeriodSummary | None"] = relationship(
        back_populates="period_record",
        cascade="all, delete-orphan",
        uselist=False,
    )


class HuaweiBillDetail(HuaweiBase):
    __tablename__ = "huawei-tfc-bill_detail"
    __table_args__ = (
        Index("huawei_tfc_ix_bd_acc", "period_id", "account_name"),
        Index("huawei_tfc_ix_bd_prod", "period_id", "product_type"),
        TABLE_OPTIONS,
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    period_id: Mapped[int] = mapped_column(
        ForeignKey(
            "huawei-tfc-billing_period.id",
            ondelete="CASCADE",
            name="huawei_tfc_fk_bd_period",
        ),
        nullable=False,
    )
    row_number: Mapped[int] = mapped_column(Integer, nullable=False)
    customer_id: Mapped[str] = mapped_column(String(64), nullable=False)
    account_name: Mapped[str] = mapped_column(
        String(150, collation="utf8mb4_bin"),
        nullable=False,
    )
    partner_account_name: Mapped[str | None] = mapped_column(String(150))
    product_type: Mapped[str | None] = mapped_column(String(150))
    product_name: Mapped[str | None] = mapped_column(String(255))
    product_id: Mapped[str | None] = mapped_column(String(100))
    billing_item: Mapped[str | None] = mapped_column(String(100))
    region: Mapped[str | None] = mapped_column(String(100))
    unit_price: Mapped[Decimal | None] = mapped_column(Numeric(28, 10))
    usage_amount: Mapped[Decimal | None] = mapped_column(Numeric(30, 10))
    usage_unit: Mapped[str | None] = mapped_column(String(50))
    customer_expenditure_usd: Mapped[Decimal] = mapped_column(
        Numeric(28, 10), nullable=False
    )
    coupons_used_usd: Mapped[Decimal] = mapped_column(Numeric(28, 10), nullable=False)
    amount_after_coupons_usd: Mapped[Decimal] = mapped_column(
        Numeric(28, 10), nullable=False
    )
    settlement_type: Mapped[str | None] = mapped_column(String(50))
    settlement_discount_pct: Mapped[Decimal | None] = mapped_column(Numeric(6, 4))
    pretax_amount_usd: Mapped[Decimal] = mapped_column(Numeric(28, 10), nullable=False)
    tax_amount_usd: Mapped[Decimal] = mapped_column(Numeric(28, 10), nullable=False)
    amount_due_usd: Mapped[Decimal] = mapped_column(Numeric(28, 10), nullable=False)
    margin_pct_applied: Mapped[Decimal] = mapped_column(Numeric(6, 4), nullable=False)
    ingreso_usd: Mapped[Decimal] = mapped_column(Numeric(28, 10), nullable=False)
    start_time_raw: Mapped[str | None] = mapped_column(String(40))
    end_time_raw: Mapped[str | None] = mapped_column(String(40))
    extra_json: Mapped[dict[str, Any] | None] = mapped_column(JSON)

    period_record: Mapped[HuaweiBillingPeriod] = relationship(back_populates="details")


class HuaweiPeriodAccountSummary(HuaweiBase):
    __tablename__ = "huawei-tfc-period_account_summary"
    __table_args__ = (
        UniqueConstraint(
            "period_id",
            "account_name",
            name="huawei_tfc_uq_pas",
        ),
        CheckConstraint(
            "margin_pct_applied IS NULL OR "
            "(margin_pct_applied >= 0 AND margin_pct_applied < 1)",
            name="huawei_tfc_ck_pas_margin",
        ),
        TABLE_OPTIONS,
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    period_id: Mapped[int] = mapped_column(
        ForeignKey(
            "huawei-tfc-billing_period.id",
            ondelete="CASCADE",
            name="huawei_tfc_fk_pas_period",
        ),
        nullable=False,
    )
    account_name: Mapped[str] = mapped_column(
        String(150, collation="utf8mb4_bin"),
        nullable=False,
    )
    customer_id: Mapped[str | None] = mapped_column(String(64))
    ingreso_usd: Mapped[Decimal] = mapped_column(Numeric(28, 10), nullable=False)
    costo_usd: Mapped[Decimal] = mapped_column(Numeric(28, 10), nullable=False)
    margin_pct_applied: Mapped[Decimal | None] = mapped_column(Numeric(6, 4))
    row_count: Mapped[int | None] = mapped_column(Integer)

    period_record: Mapped[HuaweiBillingPeriod] = relationship(
        back_populates="account_summaries"
    )


class HuaweiPeriodSummary(HuaweiBase):
    __tablename__ = "huawei-tfc-period_summary"
    __table_args__ = (TABLE_OPTIONS,)

    period_id: Mapped[int] = mapped_column(
        ForeignKey(
            "huawei-tfc-billing_period.id",
            ondelete="CASCADE",
            name="huawei_tfc_fk_ps_period",
        ),
        primary_key=True,
    )
    ingresos_usd: Mapped[Decimal] = mapped_column(Numeric(28, 10), nullable=False)
    costos_usd: Mapped[Decimal] = mapped_column(Numeric(28, 10), nullable=False)
    margen: Mapped[Decimal | None] = mapped_column(Numeric(14, 10))
    account_count: Mapped[int | None] = mapped_column(Integer)
    calculated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.current_timestamp(),
    )

    period_record: Mapped[HuaweiBillingPeriod] = relationship(back_populates="summary")
