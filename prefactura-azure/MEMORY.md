# MEMORY.md - 
Memoria del proyecto. Maximo 50 lineas: resume o elimina lo que ya no aporte.

## Estado Actual
- Azure General ahora admite como fuente el CSV de reconciliación separado
  por coma además del Excel. El CSV persiste solo filas con ProductId DZH.
- La muestra G196225807 contiene 1.524 filas; 864 cumplen el filtro DZH.
- La carga CSV convierte campos numéricos a Decimal y fechas dd-mm-yyyy/ISO;
  admite ChargeStartDate/ChargeEndDate y aliases ChangeStartDate/ChangeEndDate.
- Las pruebas de persistencia Excel y exportación anual generan un workbook
  sintético temporal; no dependen de dataExample/inputAzure.xlsx.
- Huawei identifica la hoja de origen por encabezados, normaliza fechas a
  dd-mm-yyyy al exportar y recalcula hiberus con 20 % por defecto y overrides.
- El reporte anual Huawei contiene `Resumen Huawei` y `Resumen mensual`;
  `Bill Details` sigue opcional con `include_detail=true`.
- MCA: solo generar el primer tabulado de `Reporte` (filas 1-7); no utilizar
  la hoja HEM. Sumar la columna `CHARGES/CREDITS` por encabezado; importes
  textuales USD usan punto de miles y coma decimal. Gross-up = consumo /
  (1 - pct_cargo), por período, 3 % predeterminado. Modelos y migración MCA
  crean `azure_mca_periodo` y `azure_mca_detalle`. Hoja Reporte filas 1-7,
  tasa mensual visible en fila 6; hoja Acumulado suma progresivamente y Datos
  reúne filas fuente anuales con Periodo YYYY-MM. Datos se persiste en JSON
  por detalle; los registros históricos sin JSON requieren reingestar archivos
  mensuales (reporte devuelve 409). En hojas read_only leer secuencialmente con
  iter_rows; worksheet.cell repetido provocaba cargas lentas.

## Decisiones (y por qué)
- El filtro DZH es específico del CSV nuevo para conservar el comportamiento
  del flujo Excel Azure ya existente.
- Las columnas CSV extra se ignoran; la tabla de negocio no cambia.

## Aprendizajes y errores a evitar
- No confundir ChargeStartDate/ChargeEndDate (nombres reales del CSV) con
  ChangeStartDate/ChangeEndDate; aceptar ambos nombres mediante aliases.
- Mantener el índice original del CSV al filtrar para conservar el número de
  fila de origen guardado en la base.
- No confiar en fórmulas del XLSX de entrada para calcular hiberus; recalcular
  desde Pre-tax usando los parámetros del período.

## Próximos pasos
- Validar con la nueva fuente en el entorno de prueba antes de cargarla en
  producción.