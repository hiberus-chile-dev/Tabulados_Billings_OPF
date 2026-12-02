# AGENTS.md - [Reportería/Tabulados Biling OPF]
[Proyecto orientado al procesamiento de datos de data provista por distintos proveedore de servicios para la obtención de tabulados de facturación]

## Stack y estructura
- Python 3.12

## Convenciones
- Endpoints normado según standar RESTFull
- Manejo de errores en los Endpoints: usar los códigos de estado HTTP adecuados y devolver un cuerpo de respuesta consistente, siendo RFC 9457 (Problem Details for HTTP APIs, que actualiza al antiguo RFC 7807) el estándar formal más adoptado para el formato JSON.
- Implementar diseño limpio y con buenas practicas de codificación
- Implementar Swagger para documentar y probar endpoint

## Memoria
- Al empezar, lee 'MEMORY.md' para conocer el estado del proecto y las decisiones tomadas.
- Al terminar una tarea, actualizalo: estado actual, decisiones importantes (con su por qué) y errores a evitar.
- Mantenlo breve (máximo 50 lineas): resume o elimina lo que ya no aporte
- Si algo se convierte en una regla permanente, propón movelo a 'AGENTS.md' en lugar de dejarlo en memoria.

## Contexto
Este proyecto automatiza la carga mensual de prefacturas de Azure, el
tabulado por cliente y el reporte acumulado. Los archivos de referencia están
bajo `dataExample/`; las pruebas deben generar fuentes pequeñas y
autosuficientes cuando no necesiten validar un archivo real.

## Estado actual
- La aplicación vive en el paquete `prefactura` bajo `src/`, incluida la API
  FastAPI en `src/prefactura/api/`.
- No crear una segunda capa ejecutable fuera de `src/`; la API debe delegar en
  los servicios de dominio.
- No reemplazar ni descartar cambios de trabajo existentes sin confirmación.

## Reglas de negocio conocidas
Se divide en un proceso de exportación de 4 archivos.

### Archivo 1 - Prefactura Azure General
- La fuente puede ser Excel o CSV UTF-8 separado por coma. Se requieren las
  47 columnas de Azure (`A:AU`); columnas adicionales como `PriceBenefits` se
  ignoran. El CSV nuevo incluye encabezados `ChargeStartDate` y
  `ChargeEndDate`; aceptar también los alias `ChangeStartDate` y
  `ChangeEndDate`.
- Para esta nueva fuente CSV, conservar solo las filas cuyo `ProductId`
  comienza exactamente con `DZH`, antes de validar/persistir el resto de
  campos. La carga Excel existente no cambia este filtro.
- En CSV, convertir `UnitPrice`, `Quantity`, `Subtotal`, `TaxTotal` y `Total`
  a `Decimal`, admitiendo enteros y decimales. Parsear fechas en formato
  `dd-mm-yyyy` o ISO 8601 (timestamps de origen).
- La identidad del cliente es `CustomerId`; `CustomerName` se conserva como
  dato descriptivo normalizado.
- El total mensual se calcula sumando `Total` y la cantidad sumando
  `Quantity`, incluyendo los tipos de cargo presentes en la fuente.
- La carga debe ser idempotente por proyecto, año y mes.
- El reporte de enero excluye tres clientes Telefónica mediante una regla
  configurable del período; no excluirlos del tabulado mensual.
- El porcentaje de ganancia se recibe en formato humano (por ejemplo `7.20`)
  y se guarda internamente como fracción (`0.0720`). Se aplica como
  `total / (1 - porcentaje)`, con precisión decimal y porcentaje configurable
  por período.
- Los valores de Excel que lleguen como horas o fechas en columnas monetarias
  deben convertirse explícitamente a su valor numérico antes de agregarlos.
- Los meses sin tabulado manual deben calcularse desde las líneas persistidas,
  sin copiar valores fijos.

### Archivo 2 - Prefactura Azure MCA

### Archivo 3 – Huawei Cloud / Telefónica Chile (Bill Details)
- Propósito: procesar un Excel Huawei mensual mediante `POST
  /api/v1/huawei-telefonica/process` y entregar el reporte anual mediante
  `GET /api/v1/huawei-telefonica/report`.
- Los routers van en `src/prefactura/api/huawei_tfc/`; modelos, lector,
  validaciones, cálculos, repositorio y reportes van en
  `src/prefactura/servicios/huawei_tfc/`. Se usan guiones bajos para que los
  paquetes sean importables normalmente en Python. No modificar la carga de
  Prefactura Azure General.
- Detectar la hoja de datos por sus encabezados requeridos, no por el nombre
  del archivo ni de la sheet; si hay cero o varias candidatas, devolver error
  de validación explícito. Normalizar encabezados con `strip()` e ignorar filas
  vacías. Requeridas: `Billing Cycle`, `Customer ID`, `Account Name`,
  `Partner Account Name`, `Product Type`, `Product Name`, `Product ID`,
  `Billing Item`, `Customer Expenditure(USD)`, `Coupons Used(USD)`,
  `Amount after Coupons(USD)`, `Settlement Type`, `Settlement Discount`,
  `Pre-tax Amount(USD)`, `Tax Amount(USD)`, `Amount Due(USD)`, `Start Time`,
  `End Time`. Ignorar `Hiberus sin forumla`; recalcular `hiberus` desde
  `Pre-tax Amount(USD)` usando los márgenes parametrizados, sin depender de
  fórmulas o valores copiados en el Excel de entrada.
- `Billing Cycle` debe ser único y coincidir con año/mes. Agrupar por nombre de
  cuenta exacto y sensible a mayúsculas; validar un solo Customer ID por cuenta.
  No deduplicar filas. Costo = `Pre-tax Amount(USD)`. Ingreso = costo dividido
  por `1 - margen`, usando `Decimal` sin redondear filas antes de sumar.
  Convertir Unit Price y Total Usage (Pricing Unit), cuando existan, a Decimal;
  conservar el segundo en `extra_json` con exactitud decimal. Exportar las
  fechas Start/End como `dd-mm-yyyy`.
- Parámetros por periodo: margen por defecto 20 % y override `Sendero` 10 %.
  Overrides enviados con la carga reemplazan solo los del periodo procesado;
  nuevos reprocesos no cambian otros meses. Los márgenes deben estar en
  `[0, 1)`. Cuenta nueva usa el margen por defecto.
- `POST /api/v1/huawei-telefonica/process` recibe `file`, `year`, `month` y
  opcionalmente `default_margin_pct` y `margin_overrides` como JSON. Responde
  período, reemplazo, filas, cuentas, ingreso/costo/margen, warnings y
  parámetros usados; errores de validación son HTTP 422.
- `GET /api/v1/huawei-telefonica/period/{year}/{month}` expone el resumen por
  cuenta, totales del período y reconciliación Q7. `GET
  /api/v1/huawei-telefonica/report?year=YYYY` exporta el libro anual; los
  detalles solo se incluyen con `include_detail=true`.
- Octubre 2026 de referencia: 584 filas, 32 cuentas, costo `43410.1028317`,
  ingreso `53443.4969409875`; 50 filas de Sendero usan 10 %. `CHILERAINDOOR`,
  `POC_SERVIEX` y `SIOM` deben permanecer en el resumen aunque sumen cero.
  Verificar `AJ = AH - AI` y `AQ = AO + AP`; ignorar `AH:AJ` para el cálculo
  principal salvo validación.
- Tablas nuevas, sin acceder ni modificar las de Azure General:
  `huawei-tfc-billing_period`, `huawei-tfc-bill_detail`,
  `huawei-tfc-period_account_summary`, `huawei-tfc-period_summary`.
  ORM SQLAlchemy; tablas MySQL 8 InnoDB/utf8mb4, `ENUM`, `JSON` y `DECIMAL`.
  IDs siguen el estándar existente firmado (`Integer`), no el `UNSIGNED` del
  DDL de referencia. Los nombres de tabla llevan guion y los de índices/FK
  usan `huawei_tfc_`. Migración Alembic más DDL manual en
  `migrations/huawei_tfc_ddl.sql`.
- Q1: resumen por cuenta del periodo; Q2: totales del periodo; Q3: serie
  mensual y acumulados; Q4: acumulado anual por cuenta y meses con detalle;
  Q5: cuenta por mes; Q6: detalle anual opcional; Q7: reconciliar detalle y
  resumen. Orden de cuentas con `ORDER BY LOWER(account_name)`.
- Reporte anual: incluir `Resumen Huawei` (ingresos, costos y margen en filas,
  meses en columnas) y `Resumen mensual` (detalle por cuenta). No incluir
  `Resumen HUAWEI` ni `Acumulado por cuenta`. `Bill Details` es opcional con
  `include_detail=true` y reúne todos los detalles del año en una sola hoja sin
  alterar su contenido. Los meses sin datos quedan vacíos; totales y márgenes
  del Excel deben ser fórmulas.
- Histórico: semilla idempotente para enero-agosto usando totales de
  `Resumen HUAWEI`, y septiembre usando cuentas y costos/ingresos de
  `Resumen Mensual`; no recalcular margen histórico.
- Pruebas: Huawei usa MySQL 8 local con transacciones revertidas; no usar
  SQLite ni conectarse a un host remoto. `BillingOPF` local es una copia de
  desarrollo confirmada por el usuario; no confundir con la producción remota.
- Puntos abiertos: septiembre usa márgenes por cuenta distintos de octubre;
  su costo detallado es `42287.59251906`, mientras `Resumen HUAWEI` muestra
  `42287.59`; enero-agosto solo tiene totales, sin detalle por cuenta.
- Modelos Azure bajo `servicios/azure_pf/models.py`; `db/` se reserva para
  `Base` y manejo compartido de conexiones/sesiones, no eliminarlo.
- Estado: fases A, B y C completas: esquema, carga, consultas Q1–Q7 y reporte
  anual. La fase D (semilla histórica) aún no está implementada. No aplicar
  migraciones a la base productiva remota.
- Registro de cambios: 2026-11-27 — documentado el contrato y completada la
  fase A con cuatro modelos y DDL MySQL; fase B implementó carga transaccional
  y pruebas contra la copia MySQL local; fase C añadió consulta de período,
  reconciliación Q7 y exportación anual XLSX.

### Archivo 4

## Arquitectura objetivo

- Separar ingesta/validación, transformación, persistencia y reportes.
- Mantener las reglas de negocio en funciones o servicios testeables.
- Usar SQLAlchemy y Alembic para persistencia; desarrollo y producción usan
  MySQL. SQLite en memoria se permite exclusivamente en pruebas unitarias.
- Generar el libro de salida desde la base de datos, preservando las hojas
  mensuales y `Reporte` sin depender de fórmulas o tablas dinámicas de Excel.
- Mantener la API como una capa delgada sobre los servicios de dominio.

## Datos
- Los Endpoints deben de hacer uso de Entidades que representen los objetos de base de datos de MySQL, y la salida deben ser mapeados a DTO tal como lo ordenan las buenas practicas. (No importa que el aplicativo se este corriendo en ambiente de desarrollo, qa o producción)
- Para fines de Test, se debe utilizar una base SQLite (solamente para ejecutar los test)


## Desarrollo y validación

- Usar Python 3.12 y el entorno virtual del proyecto.
- Instalar dependencias con `pip install -e ".[dev]"`.
- Ejecutar `pytest` después de implementar o modificar comportamiento.
- Para cambios de base de datos, revisar la migración generada y ejecutar
  `alembic upgrade head`.
- Añadir pruebas para validación de esquema, normalización, conversión de
  fechas/horas, idempotencia, exclusiones y cálculo del gross-up.
- No guardar secretos ni credenciales en el repositorio; usar `.env` local y
  `.env.example` como plantilla.

## Estilo

- Preferir tipos explícitos, `Decimal` para importes y validaciones claras.
- No ocultar errores de entrada: devolver diagnósticos accionables y conservar
  el contexto de la fila/columna inválida.
- Evitar cambios no relacionados y conservar compatibilidad con los formatos
  de entrada y salida de referencia.

## Forma de trabajar
- Haz solo lo que se pide: no añadas funcionalidades por tu cuenta
- cambios pequeños y enfocados: no reescribas lo que ya funciona.
- Al terminar, resume que has cambiado y cualquier decisión que deba revisa.
- Antes de iniciar una tarea, realiza primero el plan de trabajo y luego esperar mi aprobación. Para ello, antes de escribir código prepara el plan con: 
 * Como vas a calcular la data, respetando las reglas de negocio de AGENTS.md
 * Que archivos vas a modificar y que cambia en cada uno.
 * los casos límites y las dudas que debo decidir yo antes de empezar.
 * Que actualizarias en AGENTS.md y en MEMORY.md

  ## Límites
  - Siempre: actualizar 'MEMORY.md' al terminar cada tarea.
  - Pregunta antes: crear archivos nuevos, cambiar el formato de los datos guardados..
