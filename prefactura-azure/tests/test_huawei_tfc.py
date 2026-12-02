from decimal import Decimal
from contextlib import contextmanager
from io import BytesIO
from pathlib import Path

from fastapi import HTTPException, UploadFile
from openpyxl import Workbook
from openpyxl import load_workbook
import pytest
from dotenv import dotenv_values
from sqlalchemy import func, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from prefactura.api.huawei_tfc import router as huawei_router
from prefactura.servicios.huawei_tfc.ingesta.lector import (
    HuaweiValidationError,
    read_huawei_workbook,
)
from prefactura.servicios.huawei_tfc.calculo import calculate_workbook
from prefactura.servicios.huawei_tfc.models import (
    HuaweiBillDetail,
    HuaweiBillingPeriod,
    HuaweiPeriodAccountSummary,
    HuaweiPeriodSummary,
)
from prefactura.servicios.huawei_tfc.procesamiento import process_huawei_file
from prefactura.servicios.huawei_tfc.reportes.consultas import (
    get_annual_account_summary,
    get_annual_monthly_series,
    reconcile_annual_periods,
)
from prefactura.servicios.huawei_tfc.reportes.excel import export_annual_report
from prefactura.db.session import build_engine


HEADERS = [
    "Billing Cycle",
    "Customer ID",
    "Account Name",
    "Partner Account Name",
    "Product Type",
    "Product Name",
    "Product ID",
    "Billing Item",
    "Customer Expenditure(USD)",
    "Coupons Used(USD)",
    "Amount after Coupons(USD)",
    "Settlement Type",
    "Settlement Discount",
    "Pre-tax Amount(USD)",
    "Tax Amount(USD)",
    "Amount Due(USD)",
    "Start Time",
    "End Time",
    "Unit Price",
    "Usage",
    "Usage Unit",
    "Region ",
    "Hiberus sin forumla",
    "hiberus",
    "Resource Type  ",
    "Total Usage (Pricing Unit)",
]


def _workbook_bytes(
    *,
    cycle: str = "2099-10",
    include_required: bool = True,
    sheet_name: str = "Bill Details",
    extra_rows: list[list[object]] | None = None,
) -> BytesIO:
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = sheet_name
    headers = HEADERS if include_required else [
        header for header in HEADERS if header != "Billing Cycle"
    ]
    worksheet.append(headers)
    if extra_rows is None:
        extra_rows = [
            [
                cycle, "cust-sendero", "Sendero", "Partner", "Cloud", "Compute",
                "prod-1", "Usage", 100, 10, 90, "Reseller", "25%", 90, 9, 99,
                "10/01/2099 00:00:00 GMT+08:00", "10/31/2099 00:00:00 GMT+08:00",
                "0.0040000000", "17", "hours", "region-a", 123, 456, "resource-x", "17.25",
            ],
            [
                cycle, "cust-general", "General", "Partner", "Cloud", "Storage",
                "prod-2", "Usage", 80, 0, 80, "Reseller", "10%", 80, 8, 88,
                "10/01/2099 00:00:00 GMT+08:00", "10/31/2099 00:00:00 GMT+08:00",
                "0.0810000000", "992", "GB", "region-b", 789, 101, "resource-y", "992",
            ],
        ]
    for row in extra_rows:
        worksheet.append(row)
    output = BytesIO()
    workbook.save(output)
    output.seek(0)
    return output


@pytest.fixture
def mysql_transaction():
    project_root = Path(__file__).resolve().parents[1]
    env_values = dotenv_values(project_root / ".env")
    database_url = env_values.get("DATABASE_URL")
    if not database_url:
        pytest.skip("La integración Huawei requiere DATABASE_URL local definido en .env.")
    url = make_url(database_url)
    assert url.drivername == "mysql+pymysql"
    assert url.host in {"localhost", "127.0.0.1", "::1"}
    assert url.database.lower() == "billingopf"
    engine = build_engine(database_url)
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        if transaction.is_active:
            transaction.rollback()
        connection.close()
        engine.dispose()


def test_lector_normaliza_encabezados_y_ignora_filas_vacias():
    workbook = read_huawei_workbook(_workbook_bytes())
    assert workbook.billing_cycle == "2099-10"
    assert len(workbook.rows) == 2
    assert "Resource Type" in workbook.headers
    assert workbook.rows[0].values["Resource Type"] == "resource-x"


def test_lector_detecta_hoja_de_datos_con_nombre_variable():
    workbook = read_huawei_workbook(
        _workbook_bytes(sheet_name="Export proveedor octubre")
    )
    assert workbook.billing_cycle == "2099-10"
    assert len(workbook.rows) == 2


def test_lector_rechaza_varias_hojas_candidatas():
    source = _workbook_bytes(sheet_name="Bill Detail")
    workbook = load_workbook(source)
    duplicate = workbook.copy_worksheet(workbook["Bill Detail"])
    duplicate.title = "Data Export"
    duplicated_source = BytesIO()
    workbook.save(duplicated_source)
    workbook.close()
    duplicated_source.seek(0)

    with pytest.raises(HuaweiValidationError, match="varias hojas"):
        read_huawei_workbook(duplicated_source)


def test_lector_rechaza_columnas_requeridas_ausentes():
    with pytest.raises(HuaweiValidationError, match="No se encontró una hoja"):
        read_huawei_workbook(_workbook_bytes(include_required=False))


def test_calculo_recalcula_hiberus_y_normaliza_decimales_y_fechas():
    workbook = read_huawei_workbook(_workbook_bytes())
    calculation = calculate_workbook(
        workbook.rows,
        workbook.headers,
        Decimal("0.20"),
        {"Sendero": Decimal("0.10")},
    )

    sendero = calculation.details[0].values
    general = calculation.details[1].values
    assert sendero["ingreso_usd"] == Decimal("100")
    assert sendero["margin_pct_applied"] == Decimal("0.10")
    assert sendero["extra_json"]["Total Usage (Pricing Unit)"] == "17.25"
    assert sendero["start_time_raw"] == "01-10-2099"
    assert sendero["end_time_raw"] == "31-10-2099"
    assert general["ingreso_usd"] == Decimal("100")
    assert general["margin_pct_applied"] == Decimal("0.20")


def test_lector_rechaza_varios_billing_cycles():
    values = _workbook_bytes(
        extra_rows=[
            [
                "2099-10", "cust-1", "A", "Partner", "Cloud", "Product",
                "p1", "Usage", 1, 0, 1, "Reseller", "25%", 1, 0, 1,
                "start", "end", "0.1", "1", "hours", "region", None, None, "r",
            ],
            [
                "2099-11", "cust-2", "B", "Partner", "Cloud", "Product",
                "p2", "Usage", 1, 0, 1, "Reseller", "25%", 1, 0, 1,
                "start", "end", "0.1", "1", "hours", "region", None, None, "r",
            ],
        ]
    )
    with pytest.raises(HuaweiValidationError, match="Billing Cycle debe ser único"):
        read_huawei_workbook(values)


def test_process_carga_detalle_y_resumen_y_reemplaza_periodo(mysql_transaction):
    session = mysql_transaction
    workbook = _workbook_bytes()
    first = process_huawei_file(
        session, workbook, "Bill_Details_OCT-2099.xlsx", 2099, 10
    )
    assert first["period"] == "2099-10"
    assert first["replaced"] is False
    assert first["rows_loaded"] == 2
    assert first["accounts"] == 2
    assert first["ingresos_usd"] == Decimal("200")
    assert first["costos_usd"] == Decimal("170")
    assert first["margen"] == Decimal("0.15")
    assert first["parameters"]["default_margin_pct"] == Decimal("0.20")
    assert first["parameters"]["margin_overrides"] == {"Sendero": Decimal("0.10")}
    assert first["warnings"] == []

    period = session.scalar(
        select(HuaweiBillingPeriod).where(HuaweiBillingPeriod.period == "2099-10")
    )
    assert period is not None
    assert period.source == "DETAIL"
    assert Decimal(period.margin_overrides["Sendero"]) == Decimal("0.10")
    assert session.scalar(
        select(func.count()).select_from(HuaweiBillDetail).where(
            HuaweiBillDetail.period_id == period.id
        )
    ) == 2
    sendero = session.scalar(
        select(HuaweiPeriodAccountSummary).where(
            HuaweiPeriodAccountSummary.period_id == period.id,
            HuaweiPeriodAccountSummary.account_name == "Sendero",
        )
    )
    assert sendero is not None
    assert sendero.margin_pct_applied == Decimal("0.1000")
    assert sendero.costo_usd == Decimal("90.0000000000")
    assert sendero.ingreso_usd == Decimal("100.0000000000")
    summary = session.get(HuaweiPeriodSummary, period.id)
    assert summary is not None
    assert summary.ingresos_usd == Decimal("200.0000000000")

    workbook.seek(0)
    second = process_huawei_file(
        session, workbook, "Bill_Details_OCT-2099.xlsx", 2099, 10
    )
    assert second["replaced"] is True
    replacement = session.scalar(
        select(HuaweiBillingPeriod).where(HuaweiBillingPeriod.period == "2099-10")
    )
    assert replacement is not None
    assert session.scalar(
        select(func.count()).select_from(HuaweiBillDetail).where(
            HuaweiBillDetail.period_id == replacement.id
        )
    ) == 2


def test_process_aplica_parametros_solo_al_periodo_y_advierte_override_sin_cuenta(
    mysql_transaction,
):
    result = process_huawei_file(
        mysql_transaction,
        _workbook_bytes(),
        "Bill_Details_OCT-2099.xlsx",
        2099,
        10,
        default_margin_pct="0.25",
        margin_overrides='{"General": 0.15, "Missing": 0.05}',
    )
    assert result["parameters"]["default_margin_pct"] == Decimal("0.25")
    assert result["parameters"]["margin_overrides"]["General"] == Decimal("0.15")
    expected_income = Decimal("90") / Decimal("0.75") + Decimal("80") / Decimal("0.85")
    assert abs(result["ingresos_usd"] - expected_income) < Decimal("1e-25")
    assert result["warnings"] == [
        "El override para 'Missing' no se aplicó porque la cuenta no aparece en el archivo."
    ]


@pytest.mark.parametrize(
    ("default_margin", "overrides"),
    [
        ("1", None),
        ("-0.01", None),
        ("0.20", "[]"),
        ("0.20", '{"Sendero": 1.1}'),
        ("0.20", "not-json"),
    ],
)
def test_process_rechaza_parametros_invalidos(
    mysql_transaction,
    default_margin,
    overrides,
):
    with pytest.raises(HuaweiValidationError):
        process_huawei_file(
            mysql_transaction,
            _workbook_bytes(),
            "Bill_Details_OCT-2099.xlsx",
            2099,
            10,
            default_margin_pct=default_margin,
            margin_overrides=overrides,
        )


def test_process_rechaza_ciclo_distinto_sin_persistir(mysql_transaction):
    with pytest.raises(HuaweiValidationError, match="no coincide con Billing Cycle"):
        process_huawei_file(
            mysql_transaction,
            _workbook_bytes(cycle="2099-11"),
            "Bill_Details_OCT-2099.xlsx",
            2099,
            10,
        )
    assert mysql_transaction.scalar(
        select(func.count()).select_from(HuaweiBillingPeriod).where(
            HuaweiBillingPeriod.period == "2099-10"
        )
    ) == 0


def test_api_publica_endpoint_huawei_en_openapi():
    from prefactura.api.main import app

    schema = app.openapi()
    assert "/api/v1/huawei-telefonica/process" in schema["paths"]
    assert "/api/v1/huawei-telefonica/period/{year}/{month}" in schema["paths"]
    assert "/api/v1/huawei-telefonica/report" in schema["paths"]
    operation = schema["paths"]["/api/v1/huawei-telefonica/process"]["post"]
    assert operation["responses"]["422"]["description"]


@pytest.mark.parametrize("filename", ["invoice.xls", "invoice.csv"])
def test_api_rechaza_extension_no_xlsx_con_422(filename):
    upload = UploadFile(filename=filename, file=BytesIO(b"invalid"))
    with pytest.raises(HTTPException) as error:
        huawei_router.process_huawei_endpoint(
            file=upload,
            year=2099,
            month=10,
            default_margin_pct=None,
            margin_overrides=None,
        )
    assert error.value.status_code == 422


def test_consultas_anuales_y_reporte_excel(mysql_transaction, tmp_path):
    session = mysql_transaction
    process_huawei_file(
        session,
        _workbook_bytes(),
        "Bill_Details_OCT-2099.xlsx",
        2099,
        10,
    )
    process_huawei_file(
        session,
        _workbook_bytes(cycle="2099-11"),
        "Bill_Details_NOV-2099.xlsx",
        2099,
        11,
    )

    monthly = get_annual_monthly_series(session, 2099)
    assert len(monthly) == 12
    assert monthly[0]["period"] is None
    assert monthly[9]["period"] == "2099-10"
    assert monthly[10]["period"] == "2099-11"
    assert monthly[9]["ingresos_usd"] == Decimal("200")

    accounts = get_annual_account_summary(session, 2099)
    assert [row["account_name"] for row in accounts] == ["General", "Sendero"]
    sendero = next(row for row in accounts if row["account_name"] == "Sendero")
    assert sendero["months_with_data"] == [10, 11]
    assert sendero["ingresos_usd"] == Decimal("200")

    reconciliation = reconcile_annual_periods(session, 2099)
    assert len(reconciliation) == 2
    assert all(item["status"] == "ok" for item in reconciliation)

    summary_path = tmp_path / "summary.xlsx"
    export_annual_report(session, 2099, summary_path)
    summary_workbook = load_workbook(summary_path, data_only=False)
    assert summary_workbook.sheetnames == [
        "Resumen Huawei",
        "Resumen mensual",
    ]
    assert summary_workbook["Resumen Huawei"]["C2"].value is None
    assert summary_workbook["Resumen Huawei"]["L2"].value == 200
    assert summary_workbook["Resumen Huawei"]["L3"].value == 170
    assert summary_workbook["Resumen Huawei"]["L4"].value.startswith("=IFERROR(")
    assert summary_workbook["Resumen Huawei"]["O2"].value == "=SUM(C2:N2)"
    assert summary_workbook["Resumen Huawei"]["O3"].value == "=SUM(C3:N3)"
    assert summary_workbook["Resumen Huawei"]["O4"].value.startswith("=IFERROR(")
    monthly_sheet = summary_workbook["Resumen mensual"]
    assert monthly_sheet["V2"].value == 80
    assert monthly_sheet["V3"].value == 90
    assert monthly_sheet["X3"].value == 90
    assert monthly_sheet["AA2"].value.startswith("=SUM(C2,E2")
    assert monthly_sheet["AA2"].value.endswith(",Y2)")
    assert monthly_sheet["AB2"].value.startswith("=SUM(D2,F2")
    assert monthly_sheet["AB2"].value.endswith(",Z2)")
    assert monthly_sheet["U2"].fill.fgColor.rgb != monthly_sheet["V2"].fill.fgColor.rgb
    assert monthly_sheet["AA2"].font.bold is True
    assert monthly_sheet["AA2"].fill.fgColor.rgb != monthly_sheet["U2"].fill.fgColor.rgb
    assert monthly_sheet["AA4"].font.bold is True
    summary_workbook.close()

    detail_path = tmp_path / "with-details.xlsx"
    export_annual_report(session, 2099, detail_path, include_detail=True)
    detail_workbook = load_workbook(detail_path, data_only=False, read_only=True)
    assert detail_workbook.sheetnames == [
        "Resumen Huawei",
        "Resumen mensual",
        "Bill Details",
    ]
    assert detail_workbook["Bill Details"].max_row == 5
    assert detail_workbook["Bill Details"]["A2"].value == "2099-10"
    assert detail_workbook["Bill Details"]["V2"].value == 100
    assert detail_workbook["Bill Details"]["W2"].value == "01-10-2099"
    assert detail_workbook["Bill Details"]["X2"].value == "31-10-2099"
    detail_headers = [
        cell.value for cell in detail_workbook["Bill Details"][1]
    ]
    total_usage_column = detail_headers.index("Total Usage (Pricing Unit)") + 1
    assert detail_workbook["Bill Details"].cell(
        row=2, column=total_usage_column
    ).value == 17.25
    assert detail_workbook["Bill Details"]["A4"].value == "2099-11"
    detail_workbook.close()


def test_endpoint_consulta_periodo_devuelve_totales_y_reconciliacion(
    mysql_transaction, monkeypatch
):
    session = mysql_transaction
    process_huawei_file(
        session,
        _workbook_bytes(),
        "Bill_Details_OCT-2099.xlsx",
        2099,
        10,
    )

    class EngineStub:
        def dispose(self):
            pass

    @contextmanager
    def session_scope_stub(_engine):
        yield session

    monkeypatch.setattr(huawei_router, "build_engine", lambda _url: EngineStub())
    monkeypatch.setattr(huawei_router, "session_scope", session_scope_stub)
    result = huawei_router.get_huawei_period(2099, 10)

    assert result["period"] == "2099-10"
    assert result["totals"]["ingresos_usd"] == Decimal("200")
    assert [account["account_name"] for account in result["accounts"]] == [
        "General",
        "Sendero",
    ]
    assert result["reconciliation"]["status"] == "ok"


def test_reporte_con_periodo_historico_sin_resumen_por_cuenta(
    mysql_transaction, tmp_path
):
    session = mysql_transaction
    process_huawei_file(
        session,
        _workbook_bytes(),
        "Bill_Details_OCT-2099.xlsx",
        2099,
        10,
    )
    period = session.scalar(
        select(HuaweiBillingPeriod).where(HuaweiBillingPeriod.period == "2099-10")
    )
    session.execute(
        HuaweiPeriodAccountSummary.__table__.delete().where(
            HuaweiPeriodAccountSummary.period_id == period.id
        )
    )
    session.flush()

    report_path = tmp_path / "without-account-summaries.xlsx"
    export_annual_report(session, 2099, report_path)
    workbook = load_workbook(report_path, data_only=False)
    assert workbook.sheetnames == ["Resumen Huawei", "Resumen mensual"]
    assert workbook["Resumen mensual"]["AA2"].value == "=0"
    workbook.close()
