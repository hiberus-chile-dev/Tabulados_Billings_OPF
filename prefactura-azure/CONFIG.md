# Configuración y despliegue en producción

Guía para desplegar y actualizar la API `prefactura-azure` en Windows Server
2019 usando Python 3.12, MySQL y NSSM. Los comandos asumen estas rutas; ajusta
las variables si tu instalación usa otras:

```powershell
$root = "C:\Services\prefactura-azure"
$nssm = "C:\nssm\win64\nssm.exe"
$service = "PrefacturaAzure"
$python = "$root\.venv\Scripts\python.exe"
```

Ejecuta los comandos de administración del servicio desde PowerShell como
administrador. No incluyas credenciales en comandos, logs ni archivos del
repositorio.

## Qué actualizar

- **Código Python:** copia los archivos fuente actualizados al servidor y
  reinicia el servicio. No hay que compilar Python.
- **Dependencias:** si cambió `pyproject.toml`, instala las dependencias desde
  la carpeta del proyecto.
- **Esquema de base de datos:** aplica las migraciones Alembic pendientes antes
  de iniciar la versión nueva de la API.
- **Configuración NSSM:** normalmente no cambia entre despliegues. Comprueba
  que el ejecutable, `AppDirectory`, parámetros y entorno apunten al proyecto
  correcto.

## Actualización habitual

### 1. Preparar y copiar el despliegue

Prueba los cambios en desarrollo y copia la versión aprobada a
`C:\Services\prefactura-azure`. Incluye los directorios `src` y `migrations`,
además de `pyproject.toml` y `alembic.ini`. Conserva el `.env` de producción;
no lo sobrescribas con el de desarrollo. No copies el entorno `.venv` desde
otra máquina.

Antes de continuar, comprueba los archivos clave:

```powershell
Test-Path "$root\src\prefactura\api\main.py"
Test-Path "$root\pyproject.toml"
Test-Path "$root\alembic.ini"
```

### 2. Revisar la configuración del servicio y detenerlo

```powershell
& $nssm get $service Application
& $nssm get $service AppDirectory
& $nssm get $service AppParameters
& $nssm get $service AppEnvironmentExtra

& $nssm stop $service
Start-Sleep -Seconds 3
```

La configuración esperada es:

- `Application`: `C:\Services\prefactura-azure\.venv\Scripts\python.exe`
- `AppDirectory`: `C:\Services\prefactura-azure`
- `AppParameters`: `-m uvicorn prefactura.api.main:app --host 127.0.0.1 --port 8001`
- `AppEnvironmentExtra`: debe incluir `PYTHONPATH=C:\Services\prefactura-azure\src`

`AppDirectory` debe ser la raíz del proyecto, no `.venv\Scripts`. El directorio
de trabajo incorrecto puede hacer que Python no encuentre el `.env` u otro
código esperado.

Si la configuración está mal, corrígela antes de reiniciar:

```powershell
& $nssm set $service Application $python
& $nssm set $service AppParameters "-m uvicorn prefactura.api.main:app --host 127.0.0.1 --port 8001"
& $nssm set $service AppDirectory $root
& $nssm set $service AppEnvironmentExtra "PYTHONPATH=$root\src"
```

No es necesario eliminar y recrear el servicio en cada actualización. Hazlo
solo si no puedes corregir de forma fiable una configuración antigua; primero
detén el servicio, conserva la configuración de logs y cuenta de inicio de
sesión, y sigue el apartado [Recrear el servicio NSSM](#recrear-el-servicio-nssm).

### 3. Confirmar que el puerto quedó libre

El puerto configurado es `8001`. Comprueba que no quede otra instancia activa:

```powershell
$listener = Get-NetTCPConnection -LocalPort 8001 -State Listen -ErrorAction SilentlyContinue
$listener | Select-Object LocalAddress, LocalPort, OwningProcess
```

Si aparece un listener, identifica el proceso antes de detenerlo:

```powershell
$listener = Get-NetTCPConnection -LocalPort 8001 -State Listen -ErrorAction SilentlyContinue
if ($listener) {
    $listener | ForEach-Object {
        Get-CimInstance Win32_Process -Filter "ProcessId = $($_.OwningProcess)" |
            Format-List ProcessId, ParentProcessId, Name, ExecutablePath, CommandLine
    }
}
```

No mates un proceso desconocido. Si confirmas que es una instancia antigua de
esta API y que no pertenece a otro servicio, detén solo el PID identificado:

```powershell
$pidConfirmado = 1234 # Reemplaza 1234 por el PID que ya verificaste.
Stop-Process -Id $pidConfirmado
Start-Sleep -Seconds 2
Get-NetTCPConnection -LocalPort 8001 -State Listen -ErrorAction SilentlyContinue
```

El error `WinError 10048` en `api-error.log` significa que el puerto ya estaba
ocupado y Uvicorn no pudo iniciar. No intentes arrancar repetidamente el
servicio hasta liberar el puerto o elegir y configurar otro puerto de forma
coordinada con el proxy.

### 4. Instalar dependencias cuando corresponda

Solo si cambió `pyproject.toml` o hay dependencias nuevas:

```powershell
Set-Location $root
& $python -m pip install -e .
if ($LASTEXITCODE -ne 0) { throw "Falló la instalación de dependencias." }
```

No ejecutes este paso como requisito para cada cambio de código.

### 5. Aplicar migraciones de base de datos, si las hay

Confirma que el `.env` de producción apunta a la base correcta. Desde la raíz
del proyecto:

```powershell
Set-Location $root
$env:PYTHONPATH = "$root\src"
& "$root\.venv\Scripts\alembic.exe" current
& "$root\.venv\Scripts\alembic.exe" heads
```

Revisa el respaldo, la revisión actual y la migración incluida en el despliegue.
Solo cuando confirmes que la migración está destinada a producción, aplícala:

```powershell
& "$root\.venv\Scripts\alembic.exe" upgrade head
if ($LASTEXITCODE -ne 0) { throw "Falló la migración de base de datos." }
```

No ejecutes a la vez el DDL manual de `migrations` y la migración Alembic
equivalente: el DDL puede crear las tablas sin registrar la revisión y después
Alembic intentará crearlas otra vez. En particular, no uses `stamp head` como
atajo. Si el DDL ya se ejecutó manualmente, detente y compara todas las tablas,
columnas, índices, claves y restricciones con la migración correspondiente.
Solo si se verificó que el esquema está completo y coincide exactamente se
puede registrar esa revisión con `alembic stamp <revision>`; `stamp` no crea ni
valida las tablas.

### 6. Reiniciar y validar la API

```powershell
& $nssm start $service
Start-Sleep -Seconds 3
& $nssm status $service
```

Consulta el OpenAPI que está sirviendo el proceso del puerto, no solo el código
copiado:

```powershell
$spec = Invoke-RestMethod http://127.0.0.1:8001/openapi.json
$spec.paths.PSObject.Properties.Name | Sort-Object
```

Para comprobar específicamente los endpoints Huawei:

```powershell
$spec.paths.PSObject.Properties.Name |
    Where-Object { $_ -like "*huawei*" } |
    Sort-Object
```

La versión Huawei debe exponer:

- `/api/v1/huawei-telefonica/process`
- `/api/v1/huawei-telefonica/period/{year}/{month}`
- `/api/v1/huawei-telefonica/report`

Abre `http://127.0.0.1:8001/docs` y recarga con `Ctrl+F5`. Si OpenAPI ya
contiene las rutas pero Swagger no las muestra, prueba una ventana privada.

## Diagnóstico si Swagger muestra una versión anterior

### Confirmar qué código está instalado

```powershell
Test-Path "$root\src\prefactura\api\huawei_tfc\router.py"
Get-Content "$root\src\prefactura\api\main.py"
```

`main.py` debe importar `huawei_tfc_router` e incluirlo en la aplicación.
Comprueba también qué módulo y rutas carga el Python del entorno virtual:

```powershell
Set-Location $root
$env:PYTHONPATH = "$root\src"
& $python -c "import prefactura.api.main as m; print('Módulo:', m.__file__); print('Huawei:', [p for p in m.app.openapi()['paths'] if 'huawei' in p])"
```

La ruta del módulo debe estar bajo `C:\Services\prefactura-azure\src`. Si esta
prueba muestra los endpoints pero `/openapi.json` no, inspecciona el proceso
que realmente escucha en el puerto:

```powershell
$listener = Get-NetTCPConnection -LocalPort 8001 -State Listen
$listener | Select-Object LocalAddress, LocalPort, OwningProcess
$listener | ForEach-Object {
    Get-CimInstance Win32_Process -Filter "ProcessId = $($_.OwningProcess)" |
        Format-List ProcessId, ParentProcessId, Name, ExecutablePath, CommandLine
}
```

El proceso debería corresponder a la API de este despliegue. Si no corresponde,
revisa instancias antiguas o la configuración del servicio antes de detener
cualquier proceso.

### Revisar los logs

```powershell
Get-Content "$root\logs\api-error.log" -Tail 100
Get-Content "$root\logs\api.log" -Tail 100
```

Mensajes `INFO` de Alembic pueden aparecer como salida de error en PowerShell
sin indicar por sí mismos que la operación falló. Comprueba el código de salida
y busca un traceback o un error concreto. Por ejemplo, `Table already exists`
indica que las tablas se crearon antes de que Alembic registrara la revisión;
no borres tablas ni repitas migraciones a ciegas.

## Recrear el servicio NSSM

Usa esto solo si es necesario sustituir el registro/configuración del servicio.
Ejecuta PowerShell como administrador. Asegúrate primero de que el servicio
existe, de que tienes sus valores de logging y cuenta de inicio de sesión, y de
que el puerto `8001` no está siendo utilizado por otra instancia.

```powershell
& $nssm stop $service
Start-Sleep -Seconds 3
```

Confirma que no haya un listener activo en `8001` mediante los comandos del
apartado anterior. No continúes mientras el puerto siga ocupado por un proceso
que no hayas identificado.

Elimina únicamente el registro NSSM de este servicio y créalo de nuevo:

```powershell
& $nssm remove $service confirm

New-Item -ItemType Directory -Force "$root\logs" | Out-Null
& $nssm install $service $python "-m uvicorn prefactura.api.main:app --host 127.0.0.1 --port 8001"
& $nssm set $service AppDirectory $root
& $nssm set $service AppEnvironmentExtra "PYTHONPATH=$root\src"
& $nssm set $service AppStdout "$root\logs\api.log"
& $nssm set $service AppStderr "$root\logs\api-error.log"
& $nssm set $service AppRotateFiles 1
& $nssm set $service AppRotateOnline 1
& $nssm set $service AppExit Default Restart
& $nssm set $service AppRestartDelay 5000
```

Antes de iniciarlo, valida los valores:

```powershell
& $nssm get $service Application
& $nssm get $service AppDirectory
& $nssm get $service AppParameters
& $nssm get $service AppEnvironmentExtra
```

Si el servicio debe usar una cuenta dedicada, configura esa cuenta en NSSM
(pestaña **Log on**) y concede solo los permisos necesarios: lectura/ejecución
del proyecto y `.env`, escritura en `logs` y `output`, y acceso de red a MySQL.
Finalmente:

```powershell
& $nssm start $service
Start-Sleep -Seconds 3
& $nssm status $service
```

Valida `/openapi.json` y revisa los logs igual que en el procedimiento habitual.
