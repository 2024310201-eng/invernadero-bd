"""Gestión de conexiones a PostgreSQL (Supabase) usando psycopg."""

from collections.abc import Generator
from fastapi import HTTPException
import psycopg
from psycopg.rows import dict_row

from .config import get_settings


def open_connection() -> psycopg.Connection:
    """Abre una conexión a Supabase PostgreSQL configurada con filas tipo dict."""
    settings = get_settings()
    if not settings.database_url and (not settings.db_host or not settings.db_pass):
        raise RuntimeError(
            "Faltan credenciales de base de datos. Configura DATABASE_URL o DB_HOST y DB_PASS en .env."
        )
    return psycopg.connect(settings.build_dsn(), row_factory=dict_row, connect_timeout=8)


def get_db() -> Generator[psycopg.Connection, None, None]:
    """Dependencia de FastAPI que provee una conexión por petición HTTP."""
    try:
        conn = open_connection()
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Error de conexión a Supabase PostgreSQL: {exc}",
        ) from exc

    try:
        yield conn
    finally:
        conn.close()
