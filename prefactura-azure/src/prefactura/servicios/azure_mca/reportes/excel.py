import math
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from prefactura.servicios.azure_mca.models import McaDetalle, McaPeriodo
from prefactura.servicios.azure_mca.procesamiento import DEFAULT_MCA_CHARGE_PCT

MONTH_NAMES = (
    "Enero",
    "Febrero",
    "Marzo",
    "Abril",
    "Mayo",
    "Junio",
    "Julio",
    "Agosto",
    "Septiembre",
    "Octubre",
    "Noviembre",
    "Diciembre",
)


class NoMcaReportDataError(ValueError):
    pass


class McaSourceDataUnavailableError(ValueError):
    pass


def _annual_period_data(session: Session, year: int) -> dict[int, tuple[float, float]]:
    statement = (
        select(
            McaPeriodo.mes,
            McaPeriodo.pct_cargo,
            func.sum(McaDetalle.cargos_creditos_usd),
        )
        .outerjoin(McaDetalle, McaDetalle.periodo_id == McaPeriodo.id)
        .where(McaPeriodo.anio == year)
        .group_by(McaPeriodo.mes, McaPeriodo.pct_cargo)
        .order_by(McaPeriodo.mes)
    )
    return {
        int(month): (float(charge_pct), float(charges or 0.0))
        for month, charge_pct, charges in session.execute(statement)
    }


def _annual_source_rows(session: Session, year: int):
    statement = (
        select(
            McaPeriodo.mes,
            McaDetalle.hoja_origen,
            McaDetalle.fila_origen,
            McaDetalle.datos_origen,
        )
        .join(McaDetalle, McaDetalle.periodo_id == McaPeriodo.id)
        .where(McaPeriodo.anio == year)
        .order_by(McaPeriodo.mes, McaDetalle.fila_origen)
    )
    rows = session.execute(statement).all()
    if any(source_data is None for _, _, _, source_data in rows):
        raise McaSourceDataUnavailableError(
            f"Hay períodos MCA de {year} cargados antes de almacenar el dataset "
            "original. Vuelve a cargar esos archivos mensuales para incluir "
            "sus filas completas en la hoja Datos."
        )
    return rows


def _style_header(row) -> None:
    for cell in row:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F4E78")
        cell.alignment = Alignment(horizontal="center")


def _build_reporte_sheet(workbook: Workbook, year: int, data) -> None:
    worksheet = workbook.active
    worksheet.title = "Reporte"
    worksheet["B1"] = "Producto: Azure MCA"
    worksheet["C1"] = "AZURE"
    worksheet.merge_cells("B2:O2")
    worksheet["B2"] = "Consumo"
    worksheet["B2"].font = Font(bold=True, size=12)

    worksheet["B3"] = "Descripcion"
    for month, name in enumerate(MONTH_NAMES, start=3):
        worksheet.cell(row=3, column=month, value=name)
    worksheet["O3"] = "TOTAL"
    _style_header(worksheet[3][1:15])

    worksheet["B5"] = DEFAULT_MCA_CHARGE_PCT
    worksheet["B5"].number_format = "0.00%"
    worksheet["B6"] = "Cargo aplicado"
    worksheet["B7"] = "Pago por uso AZURE USD"

    grossed_values: list[float] = []
    charge_values: list[float] = []
    for month in range(1, 13):
        column = month + 2
        period_data = data.get(month)
        if period_data is None:
            continue
        charge_pct, charges = period_data
        grossed_up = charges / (1 - charge_pct)
        worksheet.cell(row=5, column=column, value=grossed_up)
        worksheet.cell(row=6, column=column, value=charge_pct)
        worksheet.cell(row=7, column=column, value=charges)
        worksheet.cell(row=5, column=column).number_format = "#,##0.00;[Red]-#,##0.00"
        worksheet.cell(row=6, column=column).number_format = "0.00%"
        worksheet.cell(row=7, column=column).number_format = "#,##0.00;[Red]-#,##0.00"
        grossed_values.append(grossed_up)
        charge_values.append(charges)

    worksheet["O5"] = math.fsum(grossed_values)
    worksheet["O7"] = math.fsum(charge_values)
    worksheet["O5"].number_format = "#,##0.00;[Red]-#,##0.00"
    worksheet["O7"].number_format = "#,##0.00;[Red]-#,##0.00"
    worksheet.freeze_panes = "C4"
    worksheet.column_dimensions["B"].width = 28
    for column in range(3, 16):
        worksheet.column_dimensions[worksheet.cell(row=3, column=column).column_letter].width = 14
    worksheet.sheet_view.showGridLines = False


def _build_accumulated_sheet(workbook: Workbook, year: int, data) -> None:
    worksheet = workbook.create_sheet("Acumulado")
    worksheet.append(
        [
            "Año",
            "Mes",
            "Cargos/Creditos USD",
            "Cargo aplicado",
            "Monto con cargo USD",
            "Cargos acumulados USD",
            "Monto con cargo acumulado USD",
        ]
    )
    _style_header(worksheet[1])

    charges_so_far: list[float] = []
    grossed_so_far: list[float] = []
    for month, name in enumerate(MONTH_NAMES, start=1):
        period_data = data.get(month)
        if period_data is None:
            charge_pct = None
            charges = None
            grossed_up = None
        else:
            charge_pct, charges = period_data
            grossed_up = charges / (1 - charge_pct)
            charges_so_far.append(charges)
            grossed_so_far.append(grossed_up)

        has_accumulated_data = bool(charges_so_far)
        worksheet.append(
            [
                year,
                name,
                charges,
                charge_pct,
                grossed_up,
                math.fsum(charges_so_far) if has_accumulated_data else None,
                math.fsum(grossed_so_far) if has_accumulated_data else None,
            ]
        )
        row = month + 1
        worksheet.cell(row=row, column=4).number_format = "0.00%"
        for column in (3, 5, 6, 7):
            worksheet.cell(row=row, column=column).number_format = (
                "#,##0.00;[Red]-#,##0.00"
            )

    worksheet.freeze_panes = "A2"
    worksheet.auto_filter.ref = f"A1:G{len(MONTH_NAMES) + 1}"
    worksheet.sheet_view.showGridLines = False
    widths = {
        "A": 10,
        "B": 16,
        "C": 24,
        "D": 18,
        "E": 24,
        "F": 26,
        "G": 34,
    }
    for column, width in widths.items():
        worksheet.column_dimensions[column].width = width


def _build_source_data_sheet(workbook: Workbook, year: int, rows) -> None:
    source_headers = list(
        dict.fromkeys(
            header
            for _, _, _, source_data in rows
            for header in source_data
        )
    )
    worksheet = workbook.create_sheet("Datos")
    worksheet.append(["Periodo", "Hoja origen", "Fila origen", *source_headers])
    _style_header(worksheet[1])

    for month, sheet_name, row_number, source_data in rows:
        worksheet.append(
            [
                f"{year:04d}-{month:02d}",
                sheet_name,
                row_number,
                *(source_data.get(header) for header in source_headers),
            ]
        )

    worksheet.freeze_panes = "A2"
    worksheet.auto_filter.ref = worksheet.dimensions
    worksheet.sheet_view.showGridLines = False
    worksheet.column_dimensions["A"].width = 14
    worksheet.column_dimensions["B"].width = 20
    worksheet.column_dimensions["C"].width = 12
    for column in range(4, len(source_headers) + 4):
        worksheet.column_dimensions[
            worksheet.cell(row=1, column=column).column_letter
        ].width = 24


def export_annual_report(session: Session, year: int, output_path: Path) -> None:
    data = _annual_period_data(session, year)
    if not data:
        raise NoMcaReportDataError(f"No hay períodos MCA cargados para {year}.")

    source_rows = _annual_source_rows(session, year)
    workbook = Workbook()
    _build_reporte_sheet(workbook, year, data)
    _build_accumulated_sheet(workbook, year, data)
    _build_source_data_sheet(workbook, year, source_rows)
    workbook.save(output_path)
