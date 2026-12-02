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