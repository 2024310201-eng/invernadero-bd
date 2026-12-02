"""Esquemas Pydantic de entrada y salida para el API del Invernadero."""

from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field


class SensorReadingIn(BaseModel):
    """Lectura individual enviada por un nodo microcontrolador (ESP32)."""

    sensor_codigo: str = Field(..., min_length=1, max_length=30, examples=["SENS_TEMP_ZN"])
    valor: float = Field(..., examples=[24.5])


class TelemetryBatchIn(BaseModel):
    """Lote de lecturas numéricas enviadas por HTTP POST desde un ESP32."""

    mac: str = Field(..., min_length=11, max_length=17, examples=["24:6F:28:AB:CD:01"])
    lecturas: list[SensorReadingIn] = Field(..., min_length=1, max_length=32)


class CommandCreateIn(BaseModel):
    """Orden manual o automática para controlar un actuador."""

    usuario_id: int = Field(..., gt=0, examples=[1])
    accion: Literal["encender", "apagar"]
    duracion_seg: int | None = Field(default=None, gt=0, le=86400, examples=[300])
    origen: Literal["manual", "automatico", "programado"] = "manual"


class CommandConfirmIn(BaseModel):
    """Confirmación enviada por el ESP32 tras intentar ejecutar un comando."""

    estado: Literal["ejecutado", "fallido"] = "ejecutado"


class AlertAttendIn(BaseModel):
    """Registro de atención de una alerta por un operador o administrador."""

    usuario_id: int = Field(..., gt=0, examples=[1])


class ApiResponse(BaseModel):
    """Envoltorio estándar de respuesta JSON."""

    success: bool = True
    timestamp: datetime
    data: dict | list
