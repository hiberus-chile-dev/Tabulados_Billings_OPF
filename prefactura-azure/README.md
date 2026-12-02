# prefactura-azure

Automatiza la carga mensual de la prefactura de Azure, persiste sus líneas y
genera tabulados por cliente y reportes acumulados. Los libros de referencia
están en `dataExample/inputAzure.xlsx` y `dataExample/outputAzure.xlsx`.

## Puesta en marcha local

1. Abre la carpeta en PyCharm y configura Python 3.12 con un entorno virtual.
2. Desde PowerShell:
   ```powershell
   .\.venv\Scripts\Activate.ps1
   pip install -e ".[dev]"
   if (!(Test-Path .env)) { Copy-Item .env.example .env }
   # Edita .env con los datos del servidor MySQL BillingOPF.
   $env:PYTHONPATH="src"
   alembic upgrade head
   pytest
   ```
3. Inicia la API:
   ```powershell
   uvicorn prefactura.api.main:app --reload
   ```
   Swagger queda disponible en `http://127.0.0.1:8000/docs`.

### Carga de un archivo

La ruta del Excel se envía al ejecutor, no está fijada en el código:

```powershell
prefactura cargar dataExample/inputAzure.xlsx 2026 11 --porcentaje 7.20
```

Se puede usar `--porcentaje 7,20`. Por defecto, cada carga regenera
`output/reporte_<año>.xlsx` con los períodos cargados de ese año.

La API recibe el Excel o CSV como multipart upload. Para el nuevo CSV de
reconciliación Azure, la ingesta conserva solo las filas cuyo `ProductId`
comienza con `DZH`; los Excel existentes mantienen el comportamiento previo:

```bash
curl -X POST http://localhost:8000/api/v1/process \
  -F "file=@dataExample/inputAzure.xlsx" \
  -F "year=2026" -F "month=11" -F "percentage=7.20"
```

El CSV debe estar separado por comas y contener las columnas Azure requeridas.
Los importes y cantidades se leen como decimales exactos; las fechas se aceptan
como `dd-mm-yyyy` o ISO 8601. Se admiten los encabezados estándar
`ChargeStartDate`/`ChargeEndDate` y sus alias `ChangeStartDate`/`ChangeEndDate`.
El ejemplo `dataExample/G196225807_BilledInvoiceRecon_c000.csv` contiene 1.524
filas, de las cuales 864 cumplen el filtro `ProductId` `DZH`.

Para descargar el reporte acumulado del año, con un resumen y una hoja de
detalle por cada mes cargado:

```http
GET /api/v1/report?year=2026
```

La respuesta es un archivo `.xlsx` con `Reporte`, una hoja de resumen mensual
y otra de detalle (por ejemplo, `septiembre` y `septiembre_detalle`) por cada
período disponible. Si no existen períodos para el año solicitado, responde
HTTP 404.

El servicio MCA se encuentra disponible como endpoint provisional en el mismo
servidor:

```http
POST /api/v1/mca/process
```

Por ahora responde con `status: "not_implemented"` y no procesa archivos ni
accede a la base de datos. Los endpoints de Azure, MCA y Huawei se publican en
el mismo Swagger: `http://127.0.0.1:8001/docs` en producción (o el puerto local
configurado).

La carga Huawei Cloud / Telefónica Chile está disponible en:

```http
POST /api/v1/huawei-telefonica/process
Content-Type: multipart/form-data

file=<archivo .xlsx>
year=2026
month=10
default_margin_pct=0.20             # opcional; fracción
margin_overrides={"Sendero":0.10}   # opcional; JSON
```

El margen predeterminado de Huawei es 20 % y el override inicial de `Sendero`
es 10 %. Se pueden configurar con `HUAWEI_TFC_DEFAULT_MARGIN_PCT` y
`HUAWEI_TFC_DEFAULT_MARGIN_OVERRIDES` en `.env`; parámetros enviados al endpoint
se aplican solo al período solicitado. La hoja de datos se detecta por sus
encabezados, por lo que el nombre del archivo y de la sheet puede variar.
`Hiberus sin forumla` se ignora y `hiberus` se recalcula por fila desde
`Pre-tax Amount(USD)` con el margen correspondiente; las fórmulas del archivo
no se usan como fuente. Se aceptan fechas de Excel, ISO y fechas del proveedor
con zona horaria; el detalle las exporta como `dd-mm-yyyy`. Unit Price y Total
Usage (Pricing Unit) se procesan con decimales exactos.

El proceso valida columnas, Billing Cycle y reconciliaciones antes del commit;
si el período ya existe se reemplaza dentro de la misma transacción. Los
errores de archivo y parámetros responden HTTP 422. Esta carga escribe
únicamente en tablas `huawei-tfc-*`.

Consultas y descarga del reporte anual:

```http
GET /api/v1/huawei-telefonica/period/2026/10
GET /api/v1/huawei-telefonica/report?year=2026
GET /api/v1/huawei-telefonica/report?year=2026&include_detail=true
```

La consulta de período devuelve totales, resumen por cuenta y reconciliación
del detalle. La descarga anual contiene, en este orden, `Resumen Huawei`
(ingresos, costos y margen por mes, en columnas) y `Resumen mensual` (detalle
mensual por cuenta). `Bill Details` se agrega solo con `include_detail=true` y
reúne en una sola hoja los detalles de todos los períodos cargados para ese
año, identificados por su período. Los meses sin datos quedan vacíos, y los
totales/márgenes del libro se calculan con fórmulas. Si no existen datos se
responde HTTP 404; una inconsistencia en la reconciliación de detalle responde
HTTP 409.

Ejemplo PowerShell para probar la carga:

```powershell
curl.exe -i -X POST "http://127.0.0.1:8001/api/v1/huawei-telefonica/process" `
  -F "file=@C:\ruta\Bill_Details_OCT-2026_TELEFONICA_CHILE.xlsx" `
  -F "year=2026" -F "month=10"
```

Las tablas Huawei deben estar creadas antes de llamar el endpoint. La migración
aditiva `a9f2c51d7b34` y `migrations/huawei_tfc_ddl.sql` crean solo esas cuatro
tablas; en desarrollo/pruebas úsese una copia MySQL local, no la base productiva.

El código está separado por servicio para facilitar futuras integraciones:

```text
src/prefactura/
├── api/
│   ├── azure_pf/router.py
│   ├── azure_mca/router.py
│   ├── huawei_tfc/             # API Huawei Cloud / Telefónica Chile
│   └── main.py                 # registra los routers en una sola aplicación
└── servicios/
    ├── azure_pf/               # ingesta, carga, transformación y reportes
    ├── azure_mca/              # lógica de negocio MCA
    └── huawei_tfc/             # modelos, validación, cálculo y persistencia
```

`api/main.py` es el punto único de entrada; el router de cada servicio se
mantiene en su propia carpeta. La configuración, el motor y las sesiones de
base de datos se comparten. El esquema Huawei se mantiene separado de
`azure_pf_*` y no cambia los routers ni la carga Azure existentes.

La carga, consultas y reporte Huawei se encuentran implementados en
`api/huawei_tfc` y `servicios/huawei_tfc`, con cuatro tablas `huawei-tfc-*`.
La migración se validó mediante SQL offline y las pruebas de integración usan
transacciones revertidas contra la copia MySQL local `BillingOPF`; no se aplicó
a producción.

Los modelos Azure están en `servicios/azure_pf/models.py` junto a su lógica de
dominio. `db/` conserva solo infraestructura compartida: metadata base y
creación de engine/sesiones; no se elimina porque la usan Azure, Huawei y
Alembic.

## Base de datos

- **Desarrollo y producción:** MySQL `BillingOPF`, configurado mediante
  `DATABASE_URL` en `.env`. La aplicación falla al iniciar si falta esta
  variable o si apunta a SQLite; no hay una base SQLite predeterminada.
- Usa este formato y sustituye los valores por los de cada entorno:
  `mysql+pymysql://USUARIO:CLAVE@HOST:3306/BillingOPF?charset=utf8mb4`.
- No guardes credenciales reales en el código ni en `.env.example`. El archivo
  `.env` está excluido de Git. Si la contraseña contiene caracteres reservados
  de URL, codifícalos; por ejemplo, `@` debe escribirse como `%40`.
- Las pruebas unitarias heredadas de Azure pueden usar SQLite en memoria;
  las pruebas de integración Huawei requieren el `.env` con una conexión al
  MySQL local `BillingOPF` y revierten sus cambios al terminar.
- Las tablas de negocio usan prefijo `azure_pf_`:
  `azure_pf_proyecto`, `azure_pf_periodo`, `azure_pf_cliente`,
  `azure_pf_linea_prefactura` y `azure_pf_regla_exclusion`. La tabla de control
  de migraciones también usa el prefijo: `azure_pf_alembic_version`.
- Aplica el esquema con `alembic upgrade head`. No generes la revisión inicial
  en el servidor ni uses `alembic stamp head`.
- La migración inicial crea las columnas con los tipos finales (incluidos
  `TEXT` para descripciones largas), para respetar el límite de tamaño de fila
  de MySQL. Como MySQL no revierte todo el DDL al fallar, esta revisión puede
  continuar si un intento anterior dejó algunas tablas creadas: despliega la
  migración actualizada y vuelve a ejecutar `alembic upgrade head`. No borres
  tablas ni marques una revisión manualmente para recuperarte de ese fallo.

## Despliegue en Windows Server 2019

1. Instala Python 3.12 x64 y copia el proyecto a una carpeta dedicada, por
   ejemplo `C:\Services\prefactura-azure`. No copies `.venv` ni archivos de
   datos locales; incluye el código, `src`, `migrations`, `pyproject.toml` y
   `alembic.ini`.
2. Desde PowerShell:
   ```powershell
   cd C:\Services\prefactura-azure
   py -3.12 -m venv .venv
   .\.venv\Scripts\python.exe -m pip install --upgrade pip
   .\.venv\Scripts\python.exe -m pip install -e .
   ```
3. En MySQL, crea la base `BillingOPF` y un usuario de aplicación con permisos
   mínimos necesarios sobre esa base. Mantén su contraseña fuera del código y
   del repositorio.
4. Crea un `.env` en la raíz. Desarrollo y producción deben apuntar a MySQL:
   ```env
   DATABASE_URL=mysql+pymysql://USUARIO:CLAVE@HOST:3306/BillingOPF?charset=utf8mb4
   PCT_GANANCIA_DEFECTO=7.20
   HUAWEI_TFC_DEFAULT_MARGIN_PCT=0.20
   HUAWEI_TFC_DEFAULT_MARGIN_OVERRIDES='{"Sendero": 0.10}'
   ```
5. Aplica la migración inicial:
   ```powershell
   $env:PYTHONPATH="src"
   .\.venv\Scripts\alembic.exe upgrade head
   ```
6. Prueba Uvicorn en un puerto libre, por ejemplo `8001`. No interfiere con la
   API Java que usa `8080`:
   ```powershell
   .\.venv\Scripts\uvicorn.exe prefactura.api.main:app --host 127.0.0.1 --port 8001
   ```
   Comprueba localmente `http://127.0.0.1:8001/docs`.
7. Para producción, instala NSSM desde su distribución oficial y abre PowerShell
   como administrador. Registra Uvicorn como servicio de Windows; reemplaza
   `C:\Services\prefactura-azure` si usas otra ruta:
   ```powershell
   $service = "PrefacturaAzure"
   $root = "C:\Services\prefactura-azure"
   $python = "$root\.venv\Scripts\python.exe"
   $nssm = "C:\Tools\nssm\win64\nssm.exe"

   New-Item -ItemType Directory -Force "$root\logs" | Out-Null
   & $nssm install $service $python "-m uvicorn prefactura.api.main:app --host 127.0.0.1 --port 8001"
   & $nssm set $service AppDirectory $root
   & $nssm set $service AppEnvironmentExtra "PYTHONPATH=src"
   & $nssm set $service AppStdout "$root\logs\api.log"
   & $nssm set $service AppStderr "$root\logs\api-error.log"
   & $nssm set $service AppRotateFiles 1
   & $nssm set $service AppRotateOnline 1
   & $nssm set $service AppExit Default Restart
   & $nssm set $service AppRestartDelay 5000
   & $nssm start $service
   ```
   En NSSM, configura la pestaña **Log on** con una cuenta de servicio dedicada
   si no usarás la cuenta de sistema. Esa cuenta necesita lectura/ejecución del
   proyecto y `.env`, escritura en `output` y `logs`, y acceso de red a MySQL.
   El `AppDirectory` permite que `python-dotenv` encuentre el `.env` del
   proyecto. Valida el servicio en
   `http://127.0.0.1:8001/docs` y revisa `logs\api-error.log` si falla.

   Comandos de administración:
   ```powershell
   & $nssm stop PrefacturaAzure
   & $nssm restart PrefacturaAzure
   & $nssm status PrefacturaAzure
   ```

   Para actualizar el código, detén el servicio, despliega los cambios, instala
   dependencias si corresponde y vuelve a iniciarlo. Si cambió el esquema,
   ejecuta `alembic upgrade head` antes del arranque.

   NSSM es el método recomendado aquí. El Programador de tareas al inicio del
   sistema también es viable como alternativa, pero debe configurarse para
   ejecutarse aunque nadie haya iniciado sesión y con política de reinicio.
8. Para acceso remoto, publica la API detrás de IIS como reverse proxy con
   HTTPS y autenticación; conserva Uvicorn enlazado a `127.0.0.1`. No expongas
   `/docs` ni Uvicorn directamente a Internet sin controles de acceso.

Esta guía es para una instalación MySQL nueva. No reemplaces ni borres un
esquema que ya contenga datos; primero planifica una migración específica.

## Modelo de datos

| Tabla | Rol |
|---|---|
| `azure_pf_proyecto` | Proyecto asociado a la automatización. |
| `azure_pf_periodo` | Período mensual, porcentaje, hash y nombre del archivo. Único por proyecto+año+mes. |
| `azure_pf_cliente` | Catálogo de clientes identificado por `CustomerId`. |
| `azure_pf_linea_prefactura` | Campos originales del Excel y métricas calculadas/persistidas. |
| `azure_pf_regla_exclusion` | Exclusiones de clientes configuradas para un período. |

El mapeo de las 47 columnas Azure está en `src/prefactura/ingesta/esquema.py`.

### Tipos de columnas de `azure_pf_linea_prefactura`

Los identificadores numéricos (`MpnId`, `Tier2MpnId` y `PublisherId`) se
almacenan como `BIGINT`; cantidades, precios e importes como `DECIMAL` para
mantener precisión; las fechas como `DATE`. Los largos de texto se ajustaron a
los valores medidos en los libros de referencia.

| Campos | Tipo SQL |
|---|---|
| `PartnerId` | `VARCHAR(100)` |
| `CustomerId` | `VARCHAR(100)` |
| `CustomerName` | `VARCHAR(250)` |
| `CustomerDomainName` | `VARCHAR(150)` |
| `CustomerCountry` | `VARCHAR(5)` |
| `InvoiceNumber` | `VARCHAR(50)` |
| `MpnId`, `Tier2MpnId`, `PublisherId` | `BIGINT` |
| `OrderId` | `VARCHAR(200)` |
| `OrderDate`, `ChargeStartDate`, `ChargeEndDate`, `PCToBCExchangeRateDate`, `SubscriptionStartDate`, `SubscriptionEndDate` | `DATE` |
| `ProductId`, `SkuId`, `AvailabilityId` | `VARCHAR(25)` |
| `SkuName` | `VARCHAR(250)` |
| `ProductName` | `VARCHAR(255)` |
| `ChargeType` | `VARCHAR(20)` |
| `UnitPrice`, `EffectiveUnitPrice` | `DECIMAL(24,12)` |
| `Quantity`, `BillableQuantity` | `DECIMAL(24,10)` |
| `Subtotal`, `TaxTotal`, `Total` | `DECIMAL(24,6)` |
| `PCToBCExchangeRate` | `DECIMAL(18,8)` |
| Descripciones, JSON y referencias largas | `TEXT` |
| `BillingFrequency` | `VARCHAR(20)` |

`BillingFrequency` es texto en el origen (por ejemplo, `Monthly`), no un número.
La fecha de tipo de cambio es `PCToBCExchangeRateDate`; se guarda como `DATE`.
`ChargeType` admite valores como `cancelImmediate` (15 caracteres), por lo que
no se limita a `VARCHAR(5)`. `ProductCategory` y `PromotionId` también quedan
incluidos.
