import os

from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    raise RuntimeError(
        "DATABASE_URL no está configurada. Define la conexión MySQL en el archivo .env."
    )
if not DATABASE_URL.startswith("mysql+pymysql://"):
    raise RuntimeError(
        "DATABASE_URL debe usar MySQL con el driver PyMySQL "
        "(mysql+pymysql://...). SQLite ya no está habilitado para la aplicación."
    )

DEFAULT_PCT_GANANCIA = os.getenv("PCT_GANANCIA_DEFECTO", "7.20")
