from datetime import datetime
from decimal import Decimal
from pathlib import Path

import xlsxwriter
from sqlalchemy import select
from sqlalchemy.orm import Session

from prefactura.servicios.huawei_tfc.models import HuaweiBillingPeriod
from prefactura.servicios.huawei_tfc.reportes.consultas import (
    get_annual_accounts_by_month,
    get_annual_details,
    get_annual_monthly_series,
    reconcile_annual_periods,
)

MONTH_NAMES = (
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
)


class NoHuaweiReportDataError(Exception):
    pass


class HuaweiReportConsistencyError(Exception):
    pass


def export_annual_report(
    session: Session,
    year: int,
    destination: str | Path,
    include_detail: bool = False,
) -> Path:
    output_path = Path(destination)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    periods_exist = session.scalar(
        select(HuaweiBillingPeriod.id)
        .where(HuaweiBillingPeriod.period_year == year)
        .limit(1)
    )
    if periods_exist is None:
        raise NoHuaweiReportDataError(f"No hay períodos Huawei cargados para {year}.")

    reconciliation = reconcile_annual_periods(session, year)
    inconsistent = [
        item["period"]
        for item in reconciliation
        if item["status"] == "mismatch"
    ]
    if inconsistent:
        raise HuaweiReportConsistencyError(
            "La reconciliación de detalle y resumen falló para los períodos: "
            + ", ".join(inconsistent)
            + "."
        )
    monthly_series = get_annual_monthly_series(session, year)
    monthly_series = get_annual_monthly_series(session, year)
    accounts_by_month = get_annual_accounts_by_month(session, year)
    details = get_annual_details(session, year) if include_detail else []

    workbook = xlsxwriter.Workbook(str(output_path))
    try:
        header_format = workbook.add_format(
            {
                "bold": True,
                "font_color": "white",
                "bg_color": "#1F4E78",
                "border": 1,
                "text_wrap": True,
            }
        )
        money_format = workbook.add_format(
            {"num_format": '#,##0.00;[Red]-#,##0.00'}
        )
        income_format = workbook.add_format(
            {"bg_color": "#F1F8F3", "num_format": '#,##0.00;[Red]-#,##0.00'}
        )
        cost_format = workbook.add_format(
            {"bg_color": "#FDF3EC", "num_format": '#,##0.00;[Red]-#,##0.00'}
        )
        total_column_format = workbook.add_format(
            {
                "bold": True,
                "bg_color": "#E8EDF5",
                "num_format": '#,##0.00;[Red]-#,##0.00',
            }
        )
        total_column_header_format = workbook.add_format(
            {
                "bold": True,
                "font_color": "white",
                "bg_color": "#536B8A",
                "border": 1,
                "text_wrap": True,
            }
        )
        total_row_format = workbook.add_format(
            {
                "bold": True,
                "bg_color": "#D9E2F3",
                "top": 2,
                "num_format": '#,##0.00;[Red]-#,##0.00',
            }
        )
        total_percent_format = workbook.add_format(
            {
                "bold": True,
                "bg_color": "#D9E2F3",
                "top": 2,
                "num_format": "0.00%",
            }
        )
        percent_format = workbook.add_format({"num_format": "0.00%"})
        month_header_format = workbook.add_format(
            {
                "bold": True,
                "font_color": "white",
                "bg_color": "#1F4E78",
                "border": 1,
                "num_format": "dd-mm-yyyy",
                "align": "center",
            }
        )

        _write_provider_monthly_summary(
            workbook,
            monthly_series,
            year,
            header_format,
            month_header_format,
            income_format,
            cost_format,
            total_column_format,
            percent_format,
            total_percent_format,
        )
        _write_account_monthly(
            workbook,
            accounts_by_month,
            header_format,
            total_column_header_format,
            income_format,
            cost_format,
            total_column_format,
            total_row_format,
        )
        if include_detail:
            _write_details(workbook, details, header_format, money_format)
    finally:
        workbook.close()
    return output_path


def _write_account_monthly(
    workbook,
    accounts_by_month,
    header_format,
    total_column_header_format,
    income_format,
    cost_format,
    total_column_format,
    total_row_format,
):
    sheet = workbook.add_worksheet("Resumen mensual")
    headers = ["Cuenta", "Customer ID"]
    for month_name in MONTH_NAMES:
        headers.extend([f"{month_name.capitalize()} ingresos", f"{month_name.capitalize()} costos"])
    headers.extend(["Ingreso anual", "Costo anual"])
    _write_headers(sheet, headers, header_format)
    sheet.write(0, 26, headers[26], total_column_header_format)
    sheet.write(0, 27, headers[27], total_column_header_format)

    for row_index, account in enumerate(accounts_by_month, start=1):
        sheet.write(row_index, 0, account["account_name"])
        if account["customer_id"] is not None:
            sheet.write(row_index, 1, account["customer_id"])
        for month, values in account["by_month"].items():
            income_column = 2 + (month - 1) * 2
            sheet.write_number(
                row_index, income_column, float(values["ingresos_usd"]), income_format
            )
            sheet.write_number(
                row_index, income_column + 1, float(values["costos_usd"]), cost_format
            )
        excel_row = row_index + 1
        income_cells = [
            f"{xlsxwriter.utility.xl_col_to_name(2 + month_index * 2)}{excel_row}"
            for month_index in range(12)
        ]
        cost_cells = [
            f"{xlsxwriter.utility.xl_col_to_name(3 + month_index * 2)}{excel_row}"
            for month_index in range(12)
        ]
        sheet.write_formula(
            row_index,
            26,
            f"=SUM({','.join(income_cells)})",
            total_column_format,
        )
        sheet.write_formula(
            row_index,
            27,
            f"=SUM({','.join(cost_cells)})",
            total_column_format,
        )

    total_row = len(accounts_by_month) + 1
    sheet.write(total_row, 0, "TOTAL", total_row_format)
    sheet.write_blank(total_row, 1, None, total_row_format)
    for column in range(2, 26):
        letter = xlsxwriter.utility.xl_col_to_name(column)
        formula = (
            f"=SUM({letter}2:{letter}{total_row})"
            if accounts_by_month
            else "=0"
        )
        sheet.write_formula(total_row, column, formula, total_row_format)
    for column in (26, 27):
        letter = xlsxwriter.utility.xl_col_to_name(column)
        formula = (
            f"=SUM({letter}2:{letter}{total_row})"
            if accounts_by_month
            else "=0"
        )
        sheet.write_formula(total_row, column, formula, total_row_format)
    sheet.set_column("A:A", 34)
    sheet.set_column("B:B", 22)
    for month_index in range(12):
        sheet.set_column(2 + month_index * 2, 2 + month_index * 2, 16, income_format)
        sheet.set_column(3 + month_index * 2, 3 + month_index * 2, 16, cost_format)
    sheet.set_column(26, 27, 18, total_column_format)
    sheet.freeze_panes(1, 2)
    sheet.autofilter(0, 0, len(accounts_by_month), len(headers) - 1)


def _write_provider_monthly_summary(
    workbook,
    monthly_series,
    year,
    header_format,
    month_header_format,
    income_format,
    cost_format,
    total_column_format,
    percent_format,
    total_percent_format,
):
    sheet = workbook.add_worksheet("Resumen Huawei")
    sheet.write_blank(0, 0, None, header_format)
    sheet.write_blank(0, 1, None, header_format)
    for month_index, monthly in enumerate(monthly_series):
        sheet.write_datetime(
            0,
            month_index + 2,
            datetime(year, monthly["month"], 1),
            month_header_format,
        )
    total_column = len(monthly_series) + 2
    sheet.write(0, total_column, "Total", header_format)

    sheet.write(1, 0, "Ingresos", header_format)
    sheet.write(1, 1, "Huawei Cloud", header_format)
    sheet.write(2, 0, "Costos", header_format)
    sheet.write_blank(2, 1, None, header_format)
    sheet.write(3, 0, "Margen", header_format)
    sheet.write_blank(3, 1, None, header_format)

    for month_index, monthly in enumerate(monthly_series):
        column = month_index + 2
        letter = xlsxwriter.utility.xl_col_to_name(column)
        if monthly["ingresos_usd"] is not None:
            sheet.write_number(
                1, column, float(monthly["ingresos_usd"]), income_format
            )
            sheet.write_number(
                2, column, float(monthly["costos_usd"]), cost_format
            )
        else:
            sheet.write_blank(1, column, None, income_format)
            sheet.write_blank(2, column, None, cost_format)
        sheet.write_formula(
            3,
            column,
            f'=IFERROR(({letter}2-{letter}3)/{letter}2,"")',
            percent_format,
        )

    first_month = xlsxwriter.utility.xl_col_to_name(2)
    last_month = xlsxwriter.utility.xl_col_to_name(total_column - 1)
    total_letter = xlsxwriter.utility.xl_col_to_name(total_column)
    sheet.write_formula(
        1,
        total_column,
        f"=SUM({first_month}2:{last_month}2)",
        total_column_format,
    )
    sheet.write_formula(
        2,
        total_column,
        f"=SUM({first_month}3:{last_month}3)",
        total_column_format,
    )
    sheet.write_formula(
        3,
        total_column,
        f'=IFERROR(({total_letter}2-{total_letter}3)/{total_letter}2,"")',
        total_percent_format,
    )
    sheet.set_column("A:A", 18)
    sheet.set_column("B:B", 20)
    sheet.set_column(2, total_column - 1, 16)
    sheet.set_column(total_column, total_column, 18)
    sheet.freeze_panes(1, 2)


def _write_details(workbook, details, header_format, money_format):
    sheet = workbook.add_worksheet("Bill Details")
    fields = [
        ("billing_cycle", "Período"),
        ("customer_id", "Customer ID"),
        ("account_name", "Account Name"),
        ("partner_account_name", "Partner Account Name"),
        ("product_type", "Product Type"),
        ("product_name", "Product Name"),
        ("product_id", "Product ID"),
        ("billing_item", "Billing Item"),
        ("region", "Region"),
        ("unit_price", "Unit Price"),
        ("usage_amount", "Usage"),
        ("usage_unit", "Usage Unit"),
        ("customer_expenditure_usd", "Customer Expenditure(USD)"),
        ("coupons_used_usd", "Coupons Used(USD)"),
        ("amount_after_coupons_usd", "Amount after Coupons(USD)"),
        ("settlement_type", "Settlement Type"),
        ("settlement_discount_pct", "Settlement Discount"),
        ("pretax_amount_usd", "Pre-tax Amount(USD)"),
        ("tax_amount_usd", "Tax Amount(USD)"),
        ("amount_due_usd", "Amount Due(USD)"),
        ("margin_pct_applied", "Margen aplicado"),
        ("ingreso_usd", "hiberus"),
        ("start_time_raw", "Start Time"),
        ("end_time_raw", "End Time"),
        ("row_number", "Fila origen"),
    ]
    extra_headers = sorted(
        {
            key
            for detail in details
            for key in (detail.extra_json or {})
        }
    )
    fields.extend((f"extra:{key}", key) for key in extra_headers)
    _write_headers(sheet, [label for _, label in fields], header_format)
    for row_index, detail in enumerate(details, start=1):
        for column_index, (field, _) in enumerate(fields):
            if field == "billing_cycle":
                value = detail.period_record.period
            elif field.startswith("extra:"):
                value = (detail.extra_json or {}).get(field[6:])
            else:
                value = getattr(detail, field)
            if value is None:
                continue
            if (
                field.startswith("extra:")
                and field[6:] == "Total Usage (Pricing Unit)"
            ):
                value = Decimal(str(value))
            if hasattr(value, "as_tuple"):
                sheet.write_number(row_index, column_index, float(value), money_format)
            elif isinstance(value, (int, float)):
                sheet.write_number(row_index, column_index, value)
            else:
                sheet.write(row_index, column_index, str(value))
    sheet.freeze_panes(1, 0)
    if details:
        sheet.autofilter(0, 0, len(details), len(fields) - 1)
    sheet.set_column(0, len(fields) - 1, 20)
    sheet.set_column("C:C", 34)
    sheet.set_column("F:F", 36)


def _write_headers(sheet, headers, header_format):
    for column, header in enumerate(headers):
        sheet.write(0, column, header, header_format)
