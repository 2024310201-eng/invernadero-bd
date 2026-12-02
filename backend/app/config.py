"""Configuración y carga de variables de entorno para Supabase PostgreSQL."""

from dataclasses import dataclass
import os
from pathlib import Path


def _load_dotenv_file(env_path: Path) -> None:
    """Carga pares KEY=VALUE de un archivo .env sin sobrescribir variables existentes."""
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


_ROOT_DIR = Path(__file__).resolve().parents[2]
_load_dotenv_file(_ROOT_DIR / ".env")


@dataclass(frozen=True)
class Settings:
    """Parámetros de configuración del backend."""

    db_host: str
    db_port: int
    db_name: str
    db_user: str
    db_pass: str
    database_url: str
    cors_origins: list[str]
    require_device_api_key: bool

    def build_dsn(self) -> str:
        """Retorna el DSN de PostgreSQL con SSL obligatorio para Supabase."""
        if self.database_url:
            if "sslmode=" in self.database_url:
                return self.database_url
            separator = "&" if "?" in self.database_url else "?"
            return f"{self.database_url}{separator}sslmode=require"
        return (
            f"host={self.db_host} "
            f"port={self.db_port} "
            f"dbname={self.db_name} "
            f"user={self.db_user} "
            f"password={self.db_pass} "
            "sslmode=require"
        )


def get_settings() -> Settings:
    """Construye la configuración actual desde variables de entorno."""
    raw_origins = os.getenv("CORS_ORIGINS", "*")
    origins = [item.strip() for item in raw_origins.split(",") if item.strip()] or ["*"]
    return Settings(
        db_host=os.getenv("DB_HOST", ""),
        db_port=int(os.getenv("DB_PORT", "5432")),
        db_name=os.getenv("DB_NAME", "postgres"),
        db_user=os.getenv("DB_USER", "postgres"),
        db_pass=os.getenv("DB_PASS", ""),
        database_url=os.getenv("DATABASE_URL", ""),
        cors_origins=origins,
        require_device_api_key=os.getenv("REQUIRE_DEVICE_API_KEY", "true").lower() == "true",
    )
