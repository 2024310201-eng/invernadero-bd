"""Rutas de control para actuadores y atención de alertas desde la web."""

from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
import psycopg

from ..db import get_db
from ..schemas import AlertAttendIn, CommandCreateIn

router = APIRouter(prefix="/api", tags=["Control y Alertas"])


@router.post("/actuadores/{actuador_id}/comandos", status_code=201)
def create_actuator_command(
    actuador_id: int,
    payload: CommandCreateIn,
    conn: psycopg.Connection = Depends(get_db),
) -> dict:
    """Encola un comando pendiente para que el ESP32 lo ejecute en el actuador."""
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT id, grupo_id, nombre
            FROM actuador
            WHERE id = %s AND eliminado = FALSE
            """,
            (actuador_id,),
        )
        actuator = cur.fetchone()
        if not actuator:
            raise HTTPException(status_code=404, detail="Actuador no encontrado.")

        cur.execute(
            """
            SELECT id
            FROM usuario
            WHERE id = %s AND activo = TRUE AND eliminado = FALSE
            """,
            (payload.usuario_id,),
        )
        if not cur.fetchone():
            raise HTTPException(status_code=404, detail="Usuario no encontrado o inactivo.")

        cur.execute(
            """
            INSERT INTO comando_actuador (
                grupo_id, usuario_id, actuador_id, accion, duracion_seg, origen, estado, creado_por
            )
            VALUES (%s, %s, %s, %s, %s, %s, 'pendiente', %s)
            RETURNING id, actuador_id, accion, duracion_seg, origen, estado, creado_en
            """,
            (
                actuator["grupo_id"],
                payload.usuario_id,
                actuador_id,
                payload.accion,
                payload.duracion_seg,
                payload.origen,
                payload.usuario_id,
            ),
        )
        command = cur.fetchone()
        conn.commit()

    return {
        "success": True,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "data": command,
    }


@router.patch("/alertas/{alerta_id}/atender")
def attend_alert(
    alerta_id: int,
    payload: AlertAttendIn,
    conn: psycopg.Connection = Depends(get_db),
) -> dict:
    """Marca una alerta como atendida por un usuario."""
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT id
            FROM usuario
            WHERE id = %s AND activo = TRUE AND eliminado = FALSE
            """,
            (payload.usuario_id,),
        )
        if not cur.fetchone():
            raise HTTPException(status_code=404, detail="Usuario no encontrado o inactivo.")

        cur.execute(
            """
            UPDATE alerta
            SET atendida = TRUE,
                atendida_por = %s,
                atendida_en = NOW(),
                editado_por = %s,
                editado_en = NOW()
            WHERE id = %s AND eliminado = FALSE
            RETURNING id, atendida, atendida_por, atendida_en
            """,
            (payload.usuario_id, payload.usuario_id, alerta_id),
        )
        updated = cur.fetchone()
        if not updated:
            raise HTTPException(status_code=404, detail="Alerta no encontrada.")
        conn.commit()

    return {
        "success": True,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "data": updated,
    }
