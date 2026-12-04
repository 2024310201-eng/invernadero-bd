"""Rutas HTTP para comunicación con microcontroladores (ESP32)."""

from datetime import datetime, timezone
import hashlib
import hmac
from fastapi import APIRouter, Depends, Header, HTTPException, Query
import psycopg

from ..automation import run_automation
from ..config import get_settings
from ..db import get_db
from ..schemas import CommandConfirmIn, TelemetryBatchIn

router = APIRouter(prefix="/api/iot", tags=["IoT Microcontroladores"])


def _authenticate_device(
    cur: psycopg.Cursor,
    mac: str,
    api_key: str | None,
) -> dict:
    """Valida que el dispositivo exista, esté activo y su X-API-Key coincida."""
    cur.execute(
        """
        SELECT id, grupo_id, zona_id, nombre, mac, api_key_hash, intervalo_seg, estado
        FROM dispositivo
        WHERE UPPER(mac) = UPPER(%s) AND eliminado = FALSE
        """,
        (mac,),
    )
    device = cur.fetchone()
    if not device:
        raise HTTPException(status_code=404, detail=f"Dispositivo con MAC {mac} no encontrado.")
    if device["estado"] != "activo":
        raise HTTPException(
            status_code=403,
            detail=f"El dispositivo {device['nombre']} está en estado '{device['estado']}'.",
        )

    settings = get_settings()
    stored_hash = device["api_key_hash"]
    if settings.require_device_api_key and stored_hash:
        if not api_key:
            raise HTTPException(status_code=401, detail="Falta el header X-API-Key.")
        candidate_hash = hashlib.sha256(api_key.encode("utf-8")).hexdigest()
        if not hmac.compare_digest(candidate_hash, stored_hash.strip()):
            raise HTTPException(status_code=401, detail="X-API-Key inválida para este dispositivo.")

    return device


def _compute_alert_level(valor: float, limite: float, minimo: float, maximo: float) -> str:
    """Calcula el nivel de alerta ('alto' o 'critico') según la desviación del umbral."""
    span = float(maximo) - float(minimo)
    diff = abs(float(valor) - float(limite))
    if span > 0 and (diff / span) >= 0.2:
        return "critico"
    if span <= 0 and diff >= 5:
        return "critico"
    return "alto"


@router.post("/lecturas")
def ingest_readings(
    payload: TelemetryBatchIn,
    x_api_key: str | None = Header(default=None),
    conn: psycopg.Connection = Depends(get_db),
) -> dict:
    """Recibe lecturas numéricas de un ESP32, actualiza lectura_actual y genera alertas."""
    with conn.cursor() as cur:
        device = _authenticate_device(cur, payload.mac, x_api_key)
        cur.execute(
            "UPDATE dispositivo SET ultima_conexion = NOW(), editado_en = NOW() WHERE id = %s",
            (device["id"],),
        )

        saved_count = 0
        alerts_created: list[dict] = []

        for item in payload.lecturas:
            cur.execute(
                """
                SELECT
                    s.id AS sensor_id,
                    s.codigo AS sensor_codigo,
                    m.nombre AS magnitud_nombre,
                    m.unidad AS magnitud_unidad,
                    d.zona_id,
                    z.nombre AS zona_nombre,
                    u.minimo AS umbral_min,
                    u.maximo AS umbral_max
                FROM sensor s
                JOIN magnitud m ON s.magnitud_id = m.id
                JOIN dispositivo d ON s.dispositivo_id = d.id
                LEFT JOIN zona z ON d.zona_id = z.id
                LEFT JOIN umbral u ON (
                    u.cultivo_id = z.cultivo_id
                    AND u.magnitud_id = s.magnitud_id
                    AND u.eliminado = FALSE
                )
                WHERE s.codigo = %s
                  AND s.dispositivo_id = %s
                  AND s.activo = TRUE
                  AND s.eliminado = FALSE
                """,
                (item.sensor_codigo, device["id"]),
            )
            sensor = cur.fetchone()
            if not sensor:
                conn.rollback()
                raise HTTPException(
                    status_code=404,
                    detail=(
                        f"Sensor '{item.sensor_codigo}' no encontrado o inactivo "
                        f"para el dispositivo {device['mac']}."
                    ),
                )

            cur.execute(
                """
                INSERT INTO lectura (grupo_id, sensor_id, valor)
                VALUES (%s, %s, %s)
                """,
                (device["grupo_id"], sensor["sensor_id"], item.valor),
            )

            cur.execute(
                """
                INSERT INTO lectura_actual (sensor_id, grupo_id, valor, fecha_hora, editado_en, eliminado)
                VALUES (%s, %s, %s, NOW(), NOW(), FALSE)
                ON CONFLICT (sensor_id) DO UPDATE SET
                    grupo_id = EXCLUDED.grupo_id,
                    valor = EXCLUDED.valor,
                    fecha_hora = EXCLUDED.fecha_hora,
                    editado_en = NOW(),
                    eliminado = FALSE
                """,
                (sensor["sensor_id"], device["grupo_id"], item.valor),
            )
            saved_count += 1

            umbral_min = sensor["umbral_min"]
            umbral_max = sensor["umbral_max"]
            if umbral_min is not None and umbral_max is not None:
                alert_type = None
                limit_val = None
                if item.valor < float(umbral_min):
                    alert_type = "minimo"
                    limit_val = float(umbral_min)
                elif item.valor > float(umbral_max):
                    alert_type = "maximo"
                    limit_val = float(umbral_max)

                if alert_type is not None and limit_val is not None:
                    nivel = _compute_alert_level(item.valor, limit_val, umbral_min, umbral_max)
                    zona_label = sensor["zona_nombre"] or "Invernadero"
                    comparacion = "por debajo del mínimo" if alert_type == "minimo" else "supera el máximo"
                    mensaje = (
                        f"{sensor['magnitud_nombre']} en {zona_label}: "
                        f"{item.valor:.2f}{sensor['magnitud_unidad']} {comparacion} "
                        f"({limit_val:.2f}{sensor['magnitud_unidad']})"
                    )[:200]
                    cur.execute(
                        """
                        INSERT INTO alerta (
                            grupo_id, zona_id, sensor_id, tipo, nivel, valor, limite, mensaje
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                        RETURNING id, tipo, nivel, valor, limite, mensaje
                        """,
                        (
                            device["grupo_id"],
                            sensor["zona_id"],
                            sensor["sensor_id"],
                            alert_type,
                            nivel,
                            item.valor,
                            limit_val,
                            mensaje,
                        ),
                    )
                    alerts_created.append(cur.fetchone())

        conn.commit()

    run_automation(conn, device["grupo_id"])

    return {
        "success": True,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "data": {
            "dispositivo": device["nombre"],
            "intervalo_seg": device["intervalo_seg"],
            "lecturas_guardadas": saved_count,
            "alertas_generadas": alerts_created,
        },
    }


@router.get("/comandos/{mac}")
def get_pending_commands(
    mac: str,
    x_api_key: str | None = Header(default=None),
    conn: psycopg.Connection = Depends(get_db),
) -> dict:
    """Devuelve comandos pendientes para que el ESP32 los ejecute en sus actuadores."""
    with conn.cursor() as cur:
        device = _authenticate_device(cur, mac, x_api_key)
        cur.execute(
            "UPDATE dispositivo SET ultima_conexion = NOW(), editado_en = NOW() WHERE id = %s",
            (device["id"],),
        )
        cur.execute(
            """
            SELECT
                ca.id AS comando_id,
                ca.actuador_id,
                act.nombre AS actuador_nombre,
                act.tipo AS actuador_tipo,
                ca.accion,
                ca.duracion_seg,
                ca.origen,
                ca.creado_en
            FROM comando_actuador ca
            JOIN actuador act ON ca.actuador_id = act.id
            WHERE act.dispositivo_id = %s
              AND ca.estado = 'pendiente'
              AND ca.eliminado = FALSE
              AND act.eliminado = FALSE
            ORDER BY ca.creado_en ASC
            """,
            (device["id"],),
        )
        comandos = cur.fetchall()
        conn.commit()

    return {
        "success": True,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "data": {
            "dispositivo": device["nombre"],
            "intervalo_seg": device["intervalo_seg"],
            "comandos": comandos,
        },
    }


@router.patch("/comandos/{comando_id}/confirmar")
def confirm_command(
    comando_id: int,
    payload: CommandConfirmIn,
    mac: str = Query(..., min_length=11, max_length=17),
    x_api_key: str | None = Header(default=None),
    conn: psycopg.Connection = Depends(get_db),
) -> dict:
    """Confirma ejecución de un comando desde el ESP32 y sincroniza estado del actuador."""
    with conn.cursor() as cur:
        device = _authenticate_device(cur, mac, x_api_key)
        cur.execute(
            """
            SELECT ca.id, ca.actuador_id, ca.accion, ca.estado
            FROM comando_actuador ca
            JOIN actuador act ON ca.actuador_id = act.id
            WHERE ca.id = %s
              AND act.dispositivo_id = %s
              AND ca.eliminado = FALSE
            """,
            (comando_id, device["id"]),
        )
        command = cur.fetchone()
        if not command:
            raise HTTPException(status_code=404, detail="Comando no encontrado para este dispositivo.")

        cur.execute(
            """
            UPDATE comando_actuador
            SET estado = %s, confirmado_en = NOW(), editado_en = NOW()
            WHERE id = %s
            RETURNING id, actuador_id, accion, estado, confirmado_en
            """,
            (payload.estado, comando_id),
        )
        updated_command = cur.fetchone()

        if payload.estado == "ejecutado":
            new_actuator_state = "encendido" if command["accion"] == "encender" else "apagado"
        else:
            new_actuator_state = "error"

        cur.execute(
            """
            UPDATE actuador
            SET estado = %s, editado_en = NOW()
            WHERE id = %s
            """,
            (new_actuator_state, command["actuador_id"]),
        )
        conn.commit()

    return {
        "success": True,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "data": {
            "comando": updated_command,
            "actuador_estado": new_actuator_state,
        },
    }
