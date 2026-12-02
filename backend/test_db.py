"""Script CLI para verificar conectividad con Supabase PostgreSQL."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.config import get_settings  # noqa: E402
from app.db import open_connection  # noqa: E402


def main() -> int:
    """Prueba la conexión a Supabase y lista los usuarios registrados."""
    settings = get_settings()
    target = settings.db_host or "(DATABASE_URL)"
    print(f"Probando conexión a Supabase PostgreSQL en: {target}...")

    try:
        with open_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT nombre, rol FROM usuario WHERE eliminado = FALSE ORDER BY id ASC")
                users = cur.fetchall()
        print("CONEXIÓN EXITOSA")
        print("Usuarios encontrados:")
        for user in users:
            print(f" - {user['nombre']} ({user['rol']})")
        return 0
    except Exception as exc:
        print(f"Error de conexión: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
