"""Reglas automáticas: comparan las lecturas del invernadero con los umbrales y encolan órdenes."""

import logging

import psycopg

logger = logging.getLogger(__name__)

# Magnitud que gobierna cada tipo de actuador y lado del umbral que lo enciende.
RULES = {
    "bomba": ("HUM_SUELO", "minimo"),
    "ventilador": ("TEMP", "maximo"),
    "calefactor": ("TEMP", "minimo"),
    "lampara": ("LUZ", "minimo"),
}

# La orden vuelve a apagar el equipo aunque se pierda la conexión con el servidor.
MAX_ON_SECONDS = {"bomba": 300}
DEFAULT_MAX_ON_SECONDS = 900

RECOVERY_FRACTION = 0.1
LAMP_HOURS = range(6, 20)


def decide(
    tipo: str,
    encendido: bool,
    valor: float | None,
    minimo: float | None,
    maximo: float | None,
    hora: int,
) -> str | None:
    """Devuelve 'encender', 'apagar' o None si el equipo debe seguir como está."""
    if tipo not in RULES:
        return None

    # Sin una lectura reciente no se mantiene encendido ningún equipo.
    if valor is None or minimo is None or maximo is None:
        return "apagar" if encendido else None
    if tipo == "lampara" and hora not in LAMP_HOURS:
        return "apagar" if encendido else None

    margin = (maximo - minimo) * RECOVERY_FRACTION
    if RULES[tipo][1] == "minimo":
        out_of_range, recovered = valor < minimo, valor >= minimo + margin
    else:
        out_of_range, recovered = valor > maximo, valor <= maximo - margin

    if encendido:
        return "apagar" if recovered else None
    return "encender" if out_of_range else None


def is_on(estado: str, last_action: str | None) -> bool:
    """Interpreta el estado; tras un fallo, el equipo sigue como estaba antes de la orden."""
    if estado == "error":
        return last_action == "apagar"
    return estado == "encendido"


def _apply_rules(cur: psycopg.Cursor, grupo_id: int) -> None:
    cur.execute(
        """
        SELECT
            act.id, act.grupo_id, act.tipo, act.estado,
            EXTRACT(HOUR FROM NOW() AT TIME ZONE 'America/Mexico_City')::int AS hora,
            (
                SELECT cm.usuario_id FROM cambio_modo cm
                WHERE cm.actuador_id = act.id AND cm.eliminado = FALSE
                ORDER BY cm.id DESC LIMIT 1
            ) AS usuario_id
        FROM actuador act
        JOIN dispositivo d ON act.dispositivo_id = d.id
        WHERE act.grupo_id = %s AND act.modo = 'automatico'
          AND act.eliminado = FALSE AND d.eliminado = FALSE
        ORDER BY act.id
        FOR UPDATE OF act
        """,
        (grupo_id,),
    )
    actuators = cur.fetchall()
    if not actuators:
        return

    cur.execute(
        """
        SELECT m.codigo, AVG(la.valor) AS valor, MIN(u.minimo) AS minimo, MAX(u.maximo) AS maximo
        FROM lectura_actual la
        JOIN sensor s ON la.sensor_id = s.id
        JOIN magnitud m ON s.magnitud_id = m.id
        JOIN dispositivo d ON s.dispositivo_id = d.id
        LEFT JOIN zona z ON d.zona_id = z.id
        LEFT JOIN umbral u ON (
            u.cultivo_id = z.cultivo_id AND u.magnitud_id = m.id AND u.eliminado = FALSE
        )
        WHERE s.grupo_id = %s AND s.activo = TRUE AND s.eliminado = FALSE AND la.eliminado = FALSE
          AND d.eliminado = FALSE
          AND la.fecha_hora >= NOW() - GREATEST(3 * d.intervalo_seg, 120) * INTERVAL '1 second'
        GROUP BY m.codigo
        """,
        (grupo_id,),
    )
    readings = {row["codigo"]: row for row in cur.fetchall()}

    for actuator in actuators:
        _apply_rule(cur, actuator, readings)


def _as_float(value: object) -> float | None:
    return None if value is None else float(value)


def _apply_rule(cur: psycopg.Cursor, actuator: dict, readings: dict[str, dict]) -> None:
    tipo = actuator["tipo"]
    if tipo not in RULES or actuator["usuario_id"] is None:
        return

    cur.execute(
        """
        SELECT
            accion, estado,
            confirmado_en + duracion_seg * INTERVAL '1 second' <= NOW() AS vencida,
            confirmado_en >= NOW() - INTERVAL '5 minutes' AS reciente
        FROM comando_actuador
        WHERE actuador_id = %s AND eliminado = FALSE AND confirmado_en IS NOT NULL
        ORDER BY confirmado_en DESC, id DESC
        LIMIT 1
        """,
        (actuator["id"],),
    )
    last = cur.fetchone() or {}

    reading = readings.get(RULES[tipo][0], {})
    encendido = is_on(actuator["estado"], last.get("accion"))
    accion = decide(
        tipo,
        encendido,
        _as_float(reading.get("valor")),
        _as_float(reading.get("minimo")),
        _as_float(reading.get("maximo")),
        actuator["hora"],
    )

    # El límite de seguridad ya apagó el equipo y la condición continúa: se renueva la orden.
    expired = last.get("accion") == "encender" and last.get("estado") == "ejecutado" and last.get("vencida")
    if accion is None and encendido and expired:
        accion = "encender"

    cur.execute(
        """
        UPDATE comando_actuador
        SET estado = 'fallido', editado_en = NOW()
        WHERE actuador_id = %s AND estado = 'pendiente' AND origen = 'automatico'
          AND eliminado = FALSE AND accion::text IS DISTINCT FROM %s::text
        """,
        (actuator["id"], accion),
    )
    if accion is None:
        return
    # Apagar se reintenta siempre; encender espera tras un fallo reciente.
    if accion == "encender" and last.get("estado") == "fallido" and last.get("reciente"):
        return

    cur.execute(
        """
        INSERT INTO comando_actuador (
            grupo_id, usuario_id, actuador_id, accion, duracion_seg, origen, estado, creado_por
        )
        SELECT %s, %s, %s, %s, %s, 'automatico', 'pendiente', %s
        WHERE NOT EXISTS (
            SELECT 1 FROM comando_actuador
            WHERE actuador_id = %s AND estado = 'pendiente' AND eliminado = FALSE
        )
        """,
        (
            actuator["grupo_id"],
            actuator["usuario_id"],
            actuator["id"],
            accion,
            MAX_ON_SECONDS.get(tipo, DEFAULT_MAX_ON_SECONDS) if accion == "encender" else None,
            actuator["usuario_id"],
            actuator["id"],
        ),
    )


def run_automation(conn: psycopg.Connection, grupo_id: int) -> None:
    """Aplica las reglas de todo el invernadero. Un fallo aquí no afecta a las lecturas ya guardadas."""
    try:
        with conn.cursor() as cur:
            _apply_rules(cur, grupo_id)
        conn.commit()
    except Exception:
        logger.exception("No se pudieron aplicar las reglas automáticas del grupo %s.", grupo_id)
        conn.rollback()
