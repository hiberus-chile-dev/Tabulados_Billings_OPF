from pathlib import Path

import xlsxwriter
from sqlalchemy import select
from sqlalchemy.orm import Session

from prefactura.servicios.huawei_tfc.models import HuaweiBillingPeriod
from prefactura.servicios.huawei_tfc.reportes.consultas import (
    get_annual_account_summary,
    get_annual_accounts_by_month,
    get_annual_details,
    get_annual_monthly_series,
    get_annual_parameters,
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
    account_summary = get_annual_account_summary(session, year)
    accounts_by_month = get_annual_accounts_by_month(session, year)
    parameters = get_annual_parameters(session, year)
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
        total_format = workbook.add_format(
            {
                "bold": True,
                "bg_color": "#D9EAF7",
                "top": 2,
                "num_format": '#,##0.00;[Red]-#,##0.00',
            }
        )
        money_format = workbook.add_format(
            {"num_format": '#,##0.00;[Red]-#,##0.00'}
        )
        percent_format = workbook.add_format({"num_format": "0.00%"})
        integer_format = workbook.add_format({"num_format": "#,##0"})

        _write_monthly_summary(
            workbook,
            monthly_series,
            header_format,
            total_format,
            money_format,
            percent_format,
        )
        _write_account_monthly(
            workbook,
            accounts_by_month,
            header_format,
            total_format,
            money_format,
        )
        _write_annual_accounts(
            workbook,
            account_summary,
            header_format,
            total_format,
            money_format,
            percent_format,
            integer_format,
        )
        _write_parameters(workbook, parameters, header_format, percent_format)
        if include_detail:
            _write_details(workbook, details, header_format, money_format)
    finally:
        workbook.close()
    return output_path


def _write_monthly_summary(
    workbook,
    monthly_series,
    header_format,
    total_format,
    money_format,
    percent_format,
):
    sheet = workbook.add_worksheet("Resumen HUAWEI")
    headers = [
        "Mes",
        "Período",
        "Fuente",
        "Ingresos USD",
        "Costos USD",
        "Margen",
        "Ingreso acumulado USD",
        "Costo acumulado USD",
        "Cuentas",
        "Filas detalle",
    ]
    _write_headers(sheet, headers, header_format)
    for row_index, monthly in enumerate(monthly_series, start=1):
        sheet.write(row_index, 0, MONTH_NAMES[monthly["month"] - 1].capitalize())
        if monthly["period"] is None:
            continue
        sheet.write(row_index, 1, monthly["period"])
        sheet.write(row_index, 2, monthly["source"])
        sheet.write_number(row_index, 3, float(monthly["ingresos_usd"]), money_format)
        sheet.write_number(row_index, 4, float(monthly["costos_usd"]), money_format)
        excel_row = row_index + 1
        sheet.write_formula(
            row_index,
            5,
            f'=IFERROR((D{excel_row}-E{excel_row})/D{excel_row},"")',
            percent_format,
        )
        sheet.write_formula(
            row_index,
            6,
            f'=IF(D{excel_row}="","",SUM($D$2:D{excel_row}))',
            money_format,
        )
        sheet.write_formula(
            row_index,
            7,
            f'=IF(E{excel_row}="","",SUM($E$2:E{excel_row}))',
            money_format,
        )
        if monthly["account_count"] is not None:
            sheet.write_number(row_index, 8, monthly["account_count"])
        if monthly["row_count"] is not None:
            sheet.write_number(row_index, 9, monthly["row_count"])
    total_row = len(monthly_series) + 1
    sheet.write(total_row, 0, "TOTAL", total_format)
    for column in (3, 4, 6, 7):
        letter = xlsxwriter.utility.xl_col_to_name(column)
        sheet.write_formula(
            total_row,
            column,
            f"=SUM({letter}2:{letter}{total_row})",
            total_format,
        )
    sheet.write_formula(
        total_row,
        5,
        f'=IFERROR((D{total_row + 1}-E{total_row + 1})/D{total_row + 1},"")',
        percent_format,
    )
    sheet.write_formula(total_row, 8, f"=SUM(I2:I{total_row})", total_format)
    sheet.write_formula(total_row, 9, f"=SUM(J2:J{total_row})", total_format)
    sheet.set_column("A:A", 16)
    sheet.set_column("B:C", 14)
    sheet.set_column("D:H", 22, money_format)
    sheet.set_column("F:F", 14, percent_format)
    sheet.set_column("I:J", 16)
    sheet.freeze_panes(1, 0)
    sheet.autofilter(0, 0, len(monthly_series), len(headers) - 1)


def _write_account_monthly(
    workbook, accounts_by_month, header_format, total_format, money_format
):
    sheet = workbook.add_worksheet("Resumen Mensual")
    headers = ["Cuenta", "Customer ID"]
    for month_name in MONTH_NAMES:
        headers.extend([f"{month_name.capitalize()} ingresos", f"{month_name.capitalize()} costos"])
    headers.extend(["Ingreso anual", "Costo anual"])
    _write_headers(sheet, headers, header_format)

    for row_index, account in enumerate(accounts_by_month, start=1):
        sheet.write(row_index, 0, account["account_name"])
        if account["customer_id"] is not None:
            sheet.write(row_index, 1, account["customer_id"])
        for month, values in account["by_month"].items():
            income_column = 2 + (month - 1) * 2
            sheet.write_number(
                row_index, income_column, float(values["ingresos_usd"]), money_format
            )
            sheet.write_number(
                row_index, income_column + 1, float(values["costos_usd"]), money_format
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
            money_format,
        )
        sheet.write_formula(
            row_index,
            27,
            f"=SUM({','.join(cost_cells)})",
            money_format,
        )

    total_row = len(accounts_by_month) + 1
    sheet.write(total_row, 0, "TOTAL", total_format)
    for column in range(2, 28):
        letter = xlsxwriter.utility.xl_col_to_name(column)
        formula = (
            f"=SUM({letter}2:{letter}{total_row})"
            if accounts_by_month
            else "=0"
        )
        sheet.write_formula(total_row, column, formula, total_format)
    sheet.set_column("A:A", 34)
    sheet.set_column("B:B", 22)
    sheet.set_column(2, 27, 16, money_format)
    sheet.freeze_panes(1, 2)
    sheet.autofilter(0, 0, len(accounts_by_month), len(headers) - 1)


def _write_annual_accounts(
    workbook,
    accounts,
    header_format,
    total_format,
    money_format,
    percent_format,
    integer_format,
):
    sheet = workbook.add_worksheet("Acumulado por cuenta")
    headers = [
        "Cuenta",
        "Customer ID",
        "Ingresos USD",
        "Costos USD",
        "Margen",
        "Filas detalle",
        "Meses con datos",
    ]
    _write_headers(sheet, headers, header_format)
    for row_index, account in enumerate(accounts, start=1):
        sheet.write(row_index, 0, account["account_name"])
        if account["customer_id"] is not None:
            sheet.write(row_index, 1, account["customer_id"])
        excel_row = row_index + 1
        sheet.write_number(row_index, 2, float(account["ingresos_usd"]), money_format)
        sheet.write_number(row_index, 3, float(account["costos_usd"]), money_format)
        sheet.write_formula(
            row_index,
            4,
            f'=IFERROR((C{excel_row}-D{excel_row})/C{excel_row},"")',
            percent_format,
        )
        sheet.write_number(row_index, 5, account["row_count"], integer_format)
        sheet.write(
            row_index,
            6,
            ", ".join(MONTH_NAMES[month - 1] for month in account["months_with_data"]),
        )

    total_row = len(accounts) + 1
    sheet.write(total_row, 0, "TOTAL", total_format)
    for column in (2, 3, 5):
        letter = xlsxwriter.utility.xl_col_to_name(column)
        sheet.write_formula(
            total_row,
            column,
            (
                f"=SUM({letter}2:{letter}{total_row})"
                if accounts
                else "=0"
            ),
            total_format if column != 5 else integer_format,
        )
    sheet.write_formula(
        total_row,
        4,
        f'=IFERROR((C{total_row + 1}-D{total_row + 1})/C{total_row + 1},"")',
        percent_format,
    )
    sheet.set_column("A:A", 34)
    sheet.set_column("B:B", 22)
    sheet.set_column("C:D", 18, money_format)
    sheet.set_column("E:E", 14, percent_format)
    sheet.set_column("F:F", 16, integer_format)
    sheet.set_column("G:G", 42)
    sheet.freeze_panes(1, 0)
    sheet.autofilter(0, 0, len(accounts), len(headers) - 1)


def _write_parameters(workbook, periods, header_format, percent_format):
    sheet = workbook.add_worksheet("Parámetros")
    headers = [
        "Período",
        "Fuente",
        "Margen predeterminado",
        "Overrides",
        "Archivo de origen",
        "SHA-256",
        "Filas",
        "Fecha de carga",
    ]
    _write_headers(sheet, headers, header_format)
    for row_index, period in enumerate(periods, start=1):
        sheet.write(row_index, 0, period.period)
        sheet.write(row_index, 1, period.source)
        if period.default_margin_pct is not None:
            sheet.write_number(
                row_index,
                2,
                float(period.default_margin_pct),
                percent_format,
            )
        if period.margin_overrides is not None:
            sheet.write(
                row_index,
                3,
                ", ".join(
                    f"{account}: {margin}"
                    for account, margin in sorted(period.margin_overrides.items())
                ),
            )
        if period.source_filename is not None:
            sheet.write(row_index, 4, period.source_filename)
        if period.file_sha256 is not None:
            sheet.write(row_index, 5, period.file_sha256)
        if period.row_count is not None:
            sheet.write_number(row_index, 6, period.row_count)
        sheet.write_datetime(
            row_index,
            7,
            period.loaded_at,
            workbook.add_format({"num_format": "yyyy-mm-dd hh:mm:ss"}),
        )
    sheet.set_column("A:B", 16)
    sheet.set_column("C:C", 22, percent_format)
    sheet.set_column("D:D", 42)
    sheet.set_column("E:E", 36)
    sheet.set_column("F:F", 68)
    sheet.set_column("G:G", 12)
    sheet.set_column("H:H", 22)
    sheet.freeze_panes(1, 0)
    if periods:
        sheet.autofilter(0, 0, len(periods), len(headers) - 1)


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
        ("ingreso_usd", "Ingreso USD"),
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
