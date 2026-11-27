# Guía del proyecto

## Contexto

Este proyecto automatiza la carga mensual de prefacturas de Azure, el
tabulado por cliente y el reporte acumulado. Los archivos de referencia están
en `dataExample/inputAzure.xlsx` y `dataExample/outputAzure.xlsx`.

## Estado actual

- La aplicación vive en el paquete `prefactura` bajo `src/`, incluida la API
  FastAPI en `src/prefactura/api/`.
- No crear una segunda capa ejecutable fuera de `src/`; la API debe delegar en
  los servicios de dominio.
- No reemplazar ni descartar cambios de trabajo existentes sin confirmación.

## Reglas de negocio conocidas
Se divide en un proceso de exportación de 4 archivos.

### Archivo 1 - Prefactura Azure General
- La fuente original tiene 47 columnas de Azure (`A:AU`) y puede incluir una
  columna adicional sin encabezado.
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

### Archivo 4

## Arquitectura objetivo

- Separar ingesta/validación, transformación, persistencia y reportes.
- Mantener las reglas de negocio en funciones o servicios testeables.
- Usar SQLAlchemy y Alembic para persistencia; desarrollo y producción usan
  MySQL. SQLite en memoria se permite exclusivamente en pruebas unitarias.
- Generar el libro de salida desde la base de datos, preservando las hojas
  mensuales y `Reporte` sin depender de fórmulas o tablas dinámicas de Excel.
- Mantener la API como una capa delgada sobre los servicios de dominio.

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
