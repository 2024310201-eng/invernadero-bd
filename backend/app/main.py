"""Punto de entrada principal del backend FastAPI para el Invernadero Inteligente UTEQ."""

from datetime import datetime, timezone
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import get_settings
from .routers import control, dashboard, iot

settings = get_settings()

app = FastAPI(
    title="API Invernadero Inteligente UTEQ",
    description=(
        "Backend REST en Python + FastAPI conectado a PostgreSQL en Supabase "
        "para telemetría numérica IoT por HTTP y control de actuadores."
    ),
    version="2.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(dashboard.router)
app.include_router(iot.router)
app.include_router(control.router)


@app.get("/health", tags=["Sistema"])
def health_check() -> dict:
    """Verificación básica de disponibilidad del servicio."""
    return {
        "status": "ok",
        "service": "invernadero-fastapi",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
