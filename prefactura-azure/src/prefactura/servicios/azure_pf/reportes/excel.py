from pathlib import Path
from decimal import Decimal

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from prefactura.servicios.azure_pf.models import LineaPrefactura, Periodo
from prefactura.servicios.azure_pf.ingesta.esquema import COLUMNAS_ORIGEN
from prefactura.servicios.azure_pf.reportes.resumen import (
    period_totals,
    report_base_total,
    report_total,
)

MONTH_NAMES = (
    "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
)


def export_period(session: Session, period: Periodo, output: str | Path) -> Path:
    """Exporta todos los períodos cargados del mismo proyecto y año."""
    destination = Path(output)
    destination.parent.mkdir(parents=True, exist_ok=True)
    periods = list(
        session.scalars(
            select(Periodo)
            .where(Periodo.proyecto_id == period.proyecto_id, Periodo.anio == period.anio)
            .order_by(Periodo.mes)
        )
    )

    with pd.ExcelWriter(destination, engine="xlsxwriter") as writer:
        workbook = writer.book
        header_format = workbook.add_format(
            {"bold": True, "font_color": "white", "bg_color": "#1F4E78", "border": 1, "align": "center"}
        )
        total_format = workbook.add_format(
            {"bold": True, "bg_color": "#D9EAF7", "top": 2, "num_format": '#,##0.00;[Red]-#,##0.00'}
        )
        integer_format = workbook.add_format({"num_format": '#,##0.00;[Red]-#,##0.00'})
        money_format = workbook.add_format({"num_format": '#,##0.00;[Red]-#,##0.00'})
        percent_format = workbook.add_format({"num_format": '0.00%'})
        report_header_format = workbook.add_format(
            {"bold": True, "font_color": "white", "bg_color": "#548235", "border": 1, "align": "center"}
        )
        report_total_format = workbook.add_format(
            {"bold": True, "bg_color": "#E2F0D9", "top": 2, "num_format": '#,##0.00;[Red]-#,##0.00'}
        )
        report_rows = []
        total_base = Decimal("0")
        total_gross_up = Decimal("0")

        for current_period in periods:
            month_name = MONTH_NAMES[current_period.mes - 1]
            lines = list(
                session.scalars(
                    select(LineaPrefactura).where(LineaPrefactura.periodo_id == current_period.id)
                )
            )
            rows = [
                {
                    "CustomerId": line.customer_id,
                    "CustomerName": line.customer_name,
                    "Quantity": line.quantity,
                    "Total": line.total,
                }
                for line in lines
            ]
            summary = (
                pd.DataFrame(rows)
                .groupby(["CustomerId", "CustomerName"], as_index=False)
                .agg(Quantity=("Quantity", "sum"), Total=("Total", "sum"))
                .sort_values("CustomerName")
            )
            quantity, monthly_total = period_totals(session, current_period.id)
            report_base = report_base_total(session, current_period)
            gross_up_total = report_total(session, current_period)
            total_base += report_base
            total_gross_up += gross_up_total

            monthly_sheet = workbook.add_worksheet(month_name)
            writer.sheets[month_name] = monthly_sheet
            columns = list(summary.columns)
            for column_index, column in enumerate(columns):
                monthly_sheet.write(0, column_index, column, header_format)
            for row_index, row in enumerate(summary.itertuples(index=False), start=1):
                monthly_sheet.write(row_index, 0, row.CustomerId)
                monthly_sheet.write(row_index, 1, row.CustomerName)
                monthly_sheet.write_number(row_index, 2, float(row.Quantity), integer_format)
                monthly_sheet.write_number(row_index, 3, float(row.Total), money_format)
            total_row = len(summary) + 1
            monthly_sheet.write(total_row, 0, "TOTAL", total_format)
            monthly_sheet.write_blank(total_row, 1, None, total_format)
            monthly_sheet.write_number(total_row, 2, float(quantity), total_format)
            monthly_sheet.write_number(total_row, 3, float(monthly_total), total_format)
            monthly_sheet.set_column("A:A", 38)
            monthly_sheet.set_column("B:B", 48)
            monthly_sheet.set_column("C:D", 16)
            monthly_sheet.freeze_panes(1, 0)
            monthly_sheet.autofilter(0, 0, total_row - 1, len(columns) - 1)

            detail_name = f"{month_name}_detalle"
            detail_sheet = workbook.add_worksheet(detail_name)
            writer.sheets[detail_name] = detail_sheet
            for column_index, (_, header, _) in enumerate(COLUMNAS_ORIGEN):
                detail_sheet.write(0, column_index, header, header_format)
            for row_index, line in enumerate(lines, start=1):
                for column_index, (_, _, attribute) in enumerate(COLUMNAS_ORIGEN):
                    value = getattr(line, attribute)
                    if value is None:
                        detail_sheet.write_blank(row_index, column_index, None)
                    elif isinstance(value, Decimal):
                        detail_sheet.write_number(row_index, column_index, float(value), money_format)
                    elif isinstance(value, (int, float)):
                        detail_sheet.write_number(row_index, column_index, value, integer_format)
                    else:
                        detail_sheet.write(row_index, column_index, value)
            detail_sheet.freeze_panes(1, 0)
            if lines:
                detail_sheet.autofilter(0, 0, len(lines), len(COLUMNAS_ORIGEN) - 1)
            for column_index, (_, header, _) in enumerate(COLUMNAS_ORIGEN):
                detail_sheet.set_column(column_index, column_index, min(max(len(header) + 2, 14), 32))

            report_rows.append(
                [
                    f"{month_name.capitalize()} {current_period.anio}",
                    "Pago por uso AZURE USD",
                    float(report_base),
                    float(current_period.pct_ganancia),
                    float(gross_up_total),
                ]
            )

        report = pd.DataFrame(
            report_rows,
            columns=["Mes", "Descripcion", "Total base", "% ganancia", "Total con gross-up"],
        )
        report.to_excel(writer, sheet_name="Reporte", index=False)
        report_sheet = writer.sheets["Reporte"]
        for column_index, column in enumerate(report.columns):
            report_sheet.write(0, column_index, column, report_header_format)
        report_sheet.set_column("A:A", 16)
        report_sheet.set_column("B:B", 30)
        report_sheet.set_column("C:C", 16, money_format)
        report_sheet.set_column("D:D", 14, percent_format)
        report_sheet.set_column("E:E", 22, money_format)
        report_sheet.freeze_panes(1, 0)
        report_sheet.autofilter(0, 0, len(report), len(report.columns) - 1)
        report_sheet.write(len(report) + 1, 0, "TOTAL", report_total_format)
        report_sheet.write_blank(len(report) + 1, 1, None, report_total_format)
        report_sheet.write_number(len(report) + 1, 2, float(total_base), report_total_format)
        report_sheet.write_blank(len(report) + 1, 3, None, report_total_format)
        report_sheet.write_number(len(report) + 1, 4, float(total_gross_up), report_total_format)
    return destination
