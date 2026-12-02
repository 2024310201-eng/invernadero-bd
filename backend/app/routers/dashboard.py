"""Rutas de lectura para el dashboard web del invernadero."""

from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Query
import psycopg

from ..db import get_db

router = APIRouter(prefix="/api", tags=["Dashboard"])


@router.get("/dashboard")
def get_dashboard(conn: psycopg.Connection = Depends(get_db)) -> dict:
    """Retorna últimas lecturas con umbrales, alertas activas y estado de actuadores."""
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                s.id AS sensor_id,
                s.codigo AS sensor_codigo,
                s.modelo AS sensor_modelo,
                m.codigo AS magnitud_codigo,
                m.nombre AS magnitud_nombre,
                m.unidad AS magnitud_unidad,
                la.valor,
                la.fecha_hora,
                z.nombre AS zona_nombre,
                c.nombre AS cultivo_nombre,
                u.minimo AS umbral_min,
                u.maximo AS umbral_max,
                CASE
                    WHEN u.minimo IS NOT NULL AND la.valor < u.minimo THEN 'bajo'
                    WHEN u.maximo IS NOT NULL AND la.valor > u.maximo THEN 'alto'
                    ELSE 'optimo'
                END AS estado_rango
            FROM lectura_actual la
            JOIN sensor s ON la.sensor_id = s.id
            JOIN magnitud m ON s.magnitud_id = m.id
            JOIN dispositivo d ON s.dispositivo_id = d.id
            LEFT JOIN zona z ON d.zona_id = z.id
            LEFT JOIN cultivo c ON z.cultivo_id = c.id
            LEFT JOIN umbral u ON (
                u.cultivo_id = c.id
                AND u.magnitud_id = m.id
                AND u.eliminado = FALSE
            )
            WHERE s.eliminado = FALSE AND la.eliminado = FALSE
            ORDER BY s.id ASC
            """
        )
        lecturas = cur.fetchall()

        cur.execute(
            """
            SELECT
                a.id,
                a.tipo,
                a.nivel,
                a.valor,
                a.limite,
                a.mensaje,
                a.fecha_hora,
                a.atendida,
                s.codigo AS sensor_codigo,
                z.nombre AS zona_nombre
            FROM alerta a
            JOIN sensor s ON a.sensor_id = s.id
            LEFT JOIN zona z ON a.zona_id = z.id
            WHERE a.atendida = FALSE AND a.eliminado = FALSE
            ORDER BY a.fecha_hora DESC
            """
        )
        alertas = cur.fetchall()

        cur.execute(
            """
            SELECT
                act.id,
                act.nombre,
                act.tipo,
                act.estado,
                d.nombre AS dispositivo_nombre
            FROM actuador act
            JOIN dispositivo d ON act.dispositivo_id = d.id
            WHERE act.eliminado = FALSE
            ORDER BY act.id ASC
            """
        )
        actuadores = cur.fetchall()

    return {
        "success": True,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "invernadero": "Invernadero Inteligente UTEQ - Jitomate Cherry",
        "data": {
            "lecturas": lecturas,
            "alertas": alertas,
            "actuadores": actuadores,
        },
    }


@router.get("/lecturas/historial/{sensor_id}")
def get_sensor_history(
    sensor_id: int,
    limit: int = Query(default=50, ge=1, le=500),
    conn: psycopg.Connection = Depends(get_db),
) -> dict:
    """Retorna el historial reciente de lecturas numéricas para un sensor."""
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT id, codigo, modelo
            FROM sensor
            WHERE id = %s AND eliminado = FALSE
            """,
            (sensor_id,),
        )
        sensor = cur.fetchone()
        if not sensor:
            raise HTTPException(status_code=404, detail="Sensor no encontrado.")

        cur.execute(
            """
            SELECT id, valor, fecha_hora
            FROM lectura
            WHERE sensor_id = %s AND eliminado = FALSE
            ORDER BY fecha_hora DESC
            LIMIT %s
            """,
            (sensor_id, limit),
        )
        historial = cur.fetchall()

    return {
        "success": True,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "data": {
            "sensor": sensor,
            "historial": historial,
        },
    }
